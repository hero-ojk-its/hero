"""
tests/test_dashboard_lampiran_kutipan_pipeline.py
1. Pilot pemulihan lampiran (#483): lampiran (is_attachment) bukan regulasi tersendiri, jadi tidak dihitung pada
   statistik regulasi dashboard; jumlah lampiran aktif dikirim terpisah di kb.attachment_docs.
2. UAT Fase 3-4 No 5: kutipan yang sudah dipotong layanan analisa (batas kata + " …") dirapikan ke batas
   kalimat/butir terakhir sebelum ditulis di Catatan Dinas (rapikan_kutipan_terpotong).
Semua data REKAAN; tidak ada layanan analisa yang dipanggil.
"""
from datetime import date, datetime, timezone
import io
import uuid

import docx
from fastapi.testclient import TestClient
import pypdf
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.models.analysis_result import AnalysisResult
from app.models.document import Document
from app.models.enums import (
    JenisAnalisa,
    KlasifikasiAkses,
    ModeAnalisa,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
)
from app.services.harmonisasi_export_service import (
    potong_teks_di_batas_kalimat,
    rapikan_kutipan_terpotong,
)


def _dok(db: Session, **kw) -> Document:
    rnd = uuid.uuid4().hex[:10]
    data = dict(
        title=f"Dokumen Rekaan {rnd}",
        regulation_number=f"{rnd}/POJK.01/2023",
        regulation_type="POJK",
        regulation_year=2023,
        release_date=date(2023, 3, 1),
        file_path_pdf=f"kb/POJK/2023/{rnd}.pdf",
        file_hash=f"hash_lampiran_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
    )
    data.update(kw)
    doc = Document(**data)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
# 1. Dashboard: lampiran tidak dihitung sebagai regulasi
# ---------------------------------------------------------------------------
def test_dashboard_lampiran_tidak_dihitung_sebagai_regulasi(client: TestClient, db_session: Session):
    utama = _dok(db_session, title="POJK Rekaan Induk 2023")
    for label in ("Abstrak", "FAQ"):
        _dok(db_session, title=f"{label} POJK Rekaan Induk 2023", is_attachment=True,
             parent_document_id=utama.id, attachment_label=label)
    _dok(db_session, title="Lampiran Rekaan Nonaktif", is_attachment=True, parent_document_id=utama.id,
         is_active=False, deactivated_reason="Rekaan nonaktif")
    # Draft kajian tetap dihitung seperti sebelumnya
    _dok(db_session, title="Draf Kajian Rekaan", document_role=PeranDokumen.draft_kajian,
         regulation_type=None, regulation_year=None, release_date=None,
         status_keberlakuan=StatusKeberlakuan.tidak_diketahui, processing_status=StatusPemrosesan.diterima,
         file_path_pdf=f"pdf/_inbox/draf_{uuid.uuid4().hex[:8]}.pdf")

    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200, resp.text
    kb = resp.json()["kb"]

    # Hitungan regulasi: tanpa lampiran
    assert kb["corpus_documents"] == 1
    assert kb["draft_documents"] == 1
    assert kb["by_status_keberlakuan"]["berlaku"] == 1
    # UAT 1.1: rincian status keberlakuan hanya corpus eksisting (draft tidak ikut), sehingga = corpus_documents
    assert kb["by_status_keberlakuan"]["tidak_diketahui"] == 0
    assert sum(kb["by_status_keberlakuan"].values()) == kb["corpus_documents"]
    assert kb["by_processing_status"]["terindeks"] == 1
    assert kb["by_processing_status"]["diterima"] == 1
    assert kb["by_regulation_type"] == [{"regulation_type": "POJK", "label": "POJK", "count": 1}]
    assert kb["by_year"] == [{"year": 2023, "label": "2023", "count": 1}]
    # Field aditif: lampiran aktif saja
    assert kb["attachment_docs"] == 2
    # Berkas fisik dan nonaktif tetap menghitung semua baris dokumen (keputusan: tidak dikecualikan)
    assert kb["placed_documents"] == 3  # induk + 2 lampiran aktif di kb/
    assert kb["inbox_documents"] == 1  # draf
    assert kb["inactive_documents"] == 1  # lampiran nonaktif


def test_dashboard_tanpa_lampiran_attachment_docs_nol(client: TestClient, db_session: Session):
    _dok(db_session)
    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200, resp.text
    kb = resp.json()["kb"]
    assert kb["attachment_docs"] == 0
    assert kb["corpus_documents"] == 1


# ---------------------------------------------------------------------------
# 2. rapikan_kutipan_terpotong
# ---------------------------------------------------------------------------
def test_rapikan_butir_terakhir_terpotong():
    teks = (
        "(1) Kalimat lengkap pertama yang cukup panjang. "
        "(2) Dalam kondisi tertentu Otoritas Jasa Keuangan …"
    )
    hasil = rapikan_kutipan_terpotong(teks)
    assert hasil == "(1) Kalimat lengkap pertama yang cukup panjang. …"
    assert hasil.endswith("pertama yang cukup panjang. …")


def test_rapikan_kalimat_terakhir_terpotong_elipsis_awal_dipertahankan():
    teks = (
        "…dengan Emiten. Penjamin wajib menyampaikan laporan kepada penjaminan Emisi Efek dengan Emiten, yang …"
    )
    hasil = rapikan_kutipan_terpotong(teks)
    assert hasil == "…dengan Emiten. …"
    assert hasil.endswith("dengan Emiten. …")


def test_rapikan_rujukan_ayat_bukan_batas():
    teks = (
        "Penyelenggara wajib menyampaikan laporan bulanan. "
        "Laporan sebagaimana dimaksud pada ayat (1) …"
    )
    hasil = rapikan_kutipan_terpotong(teks)
    assert hasil == "Penyelenggara wajib menyampaikan laporan bulanan. …"
    assert "ayat (1)" not in hasil


def test_rapikan_tiga_titik_diperlakukan_sama():
    teks = "Kalimat lengkap pertama yang utuh. Kalimat kedua terpotong sesuai dengan ..."
    assert rapikan_kutipan_terpotong(teks) == "Kalimat lengkap pertama yang utuh. …"


@pytest.mark.parametrize(
    "teks",
    [
        "Penyelenggara menyampaikan informasi dalam bentuk lain sesuai dengan …",  # tanpa batas kalimat
        "Penyelenggara menyampaikan informasi dalam bentuk lain sesuai dengan ...",
        "Kalimat lengkap. Kalimat kedua tanpa elipsis di akhir",  # tanpa elipsis di akhir
        "(2) … direktur wajib hadir dalam rapat. Ketentuan lain",  # elipsis di tengah
        "",
    ],
)
def test_rapikan_tidak_berubah(teks):
    assert rapikan_kutipan_terpotong(teks) == teks


def test_rapikan_none():
    assert rapikan_kutipan_terpotong(None) == ""


def test_rapikan_lalu_potong_tetap_di_bawah_batas():
    teks = "Kalimat lengkap pertama yang utuh. Kalimat kedua terpotong sesuai dengan …"
    assert potong_teks_di_batas_kalimat(rapikan_kutipan_terpotong(teks), 600) == "Kalimat lengkap pertama yang utuh. …"


# ---------------------------------------------------------------------------
# 3. Ekspor Catatan Dinas: kutipan & alasan terpotong dirapikan
# ---------------------------------------------------------------------------
@pytest.fixture
def pengaturan_ekspor(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)


def _rata(teks: str) -> str:
    return " ".join(teks.split())


def _teks_docx(content: bytes) -> str:
    d = docx.Document(io.BytesIO(content))
    baris = [p.text for p in d.paragraphs]
    for tbl in d.tables:
        for row in tbl.rows:
            for cell in row.cells:
                baris.append(cell.text)
    return _rata("\n".join(baris))


def _teks_pdf(content: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(content))
    return _rata(" ".join(page.extract_text() or "" for page in reader.pages))


KUTIPAN_PIPELINE = (
    "Penjamin wajib menyampaikan laporan kepada Otoritas Jasa Keuangan setiap bulan. "
    "Laporan dapat disampaikan dalam bentuk lain sesuai dengan …"
)
ALASAN_PIPELINE = "Rumusan kewajiban pelaporan berbeda. Pasal pembanding mengatur jangka waktu yang …"


def test_ekspor_catatan_dinas_kutipan_pipeline_dirapikan(
    client: TestClient, db_session: Session, pengaturan_ekspor
):
    draft = _dok(db_session, title="Draf Kajian Rekaan Kutipan Pipeline", document_role=PeranDokumen.draft_kajian,
                 regulation_year=2026, release_date=date(2026, 1, 1))
    temuan = {"id": "t-kp-1", "jenis": "pasal_baru", "pasal_draft": "Pasal 1", "kutipan_draft": KUTIPAN_PIPELINE,
              "alasan": ALASAN_PIPELINE, "tingkat": "sedang", "keyakinan": 0.7}
    db_session.add(AnalysisResult(
        document_id=draft.id,
        kind=JenisAnalisa.harmonisasi,
        mode=ModeAnalisa.deterministik,
        params_hash="params-kutipan-" + uuid.uuid4().hex[:16],
        source_fingerprint=f"hash:{draft.file_hash}",
        result={"versi": "1.0", "temuan": [temuan]},
        ml_version="1.0",
        duration_ms=10,
        created_at=datetime.now(timezone.utc),
    ))
    db_session.commit()

    url = f"/api/v1/documents/{draft.id}/harmonisasi/ekspor/catatan-dinas"
    for fmt, ekstrak in (("docx", _teks_docx), ("pdf", _teks_pdf)):
        resp = client.post(url, json={"format": fmt})
        assert resp.status_code == 200, resp.text
        teks = ekstrak(resp.content)
        assert (
            "Pasal 1 mengatur bahwa Penjamin wajib menyampaikan laporan kepada Otoritas Jasa Keuangan setiap bulan. …"
            in teks
        ), fmt
        assert "sesuai dengan" not in teks, fmt
        assert "Rumusan kewajiban pelaporan berbeda. …" in teks, fmt
        assert "jangka waktu yang" not in teks, fmt
