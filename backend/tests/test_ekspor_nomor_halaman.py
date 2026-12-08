"""
Nomor halaman "Halaman N dari M" pada ekspor Catatan Dinas dan Draft Tanggapan PoV (DOCX + PDF).

Renderer bersama (`render_catatan_dinas_docx` / `render_catatan_dinas_pdf`):
- PDF: setiap halaman memuat "Halaman N dari M" (M = jumlah halaman sebenarnya).
- DOCX: footer section memuat field PAGE dan NUMPAGES; kalimat FOOTER_URD tetap satu kali di isi, tidak di footer.

Data rekaan, cukup panjang sampai PDF >= 3 halaman.
"""

from datetime import date, datetime, timezone
import io
import os
import re
import uuid
import zipfile
from typing import Any

import httpx
import pypdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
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
from app.routers.ml_gateway import get_ml_client
from app.services.harmonisasi_export_service import FOOTER_URD

JUMLAH_PASAL = 45
ALASAN_PANJANG = (
    "Rumusan rekaan pada pasal ini memuat kewajiban pelaporan berkala yang berbeda jangka waktunya dengan "
    "ketentuan pembanding rekaan, sehingga berpotensi menimbulkan penafsiran ganda bagi penyelenggara dan "
    "perlu diselaraskan sebelum rancangan ditetapkan."
)


@pytest.fixture(autouse=True)
def pengaturan_ml(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


def _dok(db: Session, judul: str, peran: PeranDokumen) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title=judul,
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_nomor_halaman_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=peran,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
        full_text=f"Isi teks rekaan {judul}",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _simpan_contoh(nama: str, content: bytes) -> None:
    """Opsional: simpan berkas contoh bila HERO_CONTOH_NOMOR_HALAMAN diset (pemeriksaan visual manual)."""
    folder = os.environ.get("HERO_CONTOH_NOMOR_HALAMAN")
    if folder:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, nama), "wb") as f:
            f.write(content)


# ---------------------------------------------------------------------------
# Pembuat ekspor (lewat endpoint)
# ---------------------------------------------------------------------------

def _ekspor_catatan_dinas(client: TestClient, db: Session, fmt: str) -> bytes:
    draft = _dok(db, "Rancangan POJK Rekaan Nomor Halaman", PeranDokumen.draft_kajian)
    pembanding = _dok(db, "POJK Rekaan Pembanding Nomor Halaman", PeranDokumen.corpus_eksisting)
    temuan = [
        {
            "id": f"t-pasal-{i}",
            "jenis": "konflik" if i % 2 else "menggantikan",
            "pasal_draft": f"Pasal {i}",
            "pembanding": {"document_id": pembanding.id, "nomor": "POJK 1/2020", "pasal": f"Pasal {i + 3}"},
            "alasan": f"{ALASAN_PANJANG} (butir rekaan {i})",
            "tingkat": "tinggi",
            "keyakinan": 0.8,
        }
        for i in range(1, JUMLAH_PASAL + 1)
    ]
    db.add(AnalysisResult(
        document_id=draft.id,
        kind=JenisAnalisa.harmonisasi,
        mode=ModeAnalisa.deterministik,
        params_hash="params-" + uuid.uuid4().hex[:16],
        source_fingerprint=f"hash:{draft.file_hash}",
        result={"versi": "1.0", "temuan": temuan},
        ml_version="1.0",
        duration_ms=100,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    resp = client.post(
        f"/api/v1/documents/{draft.id}/harmonisasi/ekspor/catatan-dinas",
        json={"format": fmt, "nomor_cd": "CD-REKAAN/01/2026"},
    )
    assert resp.status_code == 200, resp.text
    _simpan_contoh(f"catatan_dinas_rekaan.{fmt}", resp.content)
    return resp.content


def _laporan_pov(draft_id: int) -> dict[str, Any]:
    pasal = [
        {
            "pasal": f"Pasal {i}",
            "halaman": i,
            "narasi": f"Pasal {i} rekaan mengatur kewajiban penyelenggara. {ALASAN_PANJANG}",
            "usulan": f"Kami mengusulkan penyesuaian rumusan Pasal {i} rekaan agar selaras dan dapat diterapkan.",
            "temuan": None,
            "dasar": [],
        }
        for i in range(1, JUMLAH_PASAL + 1)
    ]
    return {
        "versi": "0.1-rekaan",
        "profil": {"id": "it", "nama": "Unit Bisnis IT"},
        "draft": {"judul": "Rancangan POJK Rekaan", "perihal": "Rekaan", "pasal": JUMLAH_PASAL, "document_id": draft_id},
        "surat": {
            "kepada": "Kepala Departemen Rekaan",
            "dari": "Analis Eksekutif Rekaan",
            "hal": "Tanggapan atas Rancangan POJK Rekaan",
            "tanggal": "(diisi manual)",
            "pembuka": "Sehubungan dengan permintaan tanggapan atas draft rekaan, kami sampaikan tanggapan berikut:",
            "butir": [
                {"nomor": 1, "judul": "Latar Belakang", "isi": "Draft rekaan untuk uji nomor halaman."},
                {"nomor": 2, "judul": "Pokok Tanggapan", "isi": "Terdapat banyak pasal rekaan:", "pasal": pasal},
            ],
            "penutup": "Demikian kami sampaikan, terima kasih.",
        },
        "pasal_berdampak": [
            {"pasal": p["pasal"], "halaman": p["halaman"], "narasi": p["narasi"], "usulan": p["usulan"],
             "harmonisasi": None, "wajib": True}
            for p in pasal
        ],
        "kelengkapan": {"wajib": JUMLAH_PASAL, "sudah": 0, "belum": JUMLAH_PASAL},
        "ringkasan": {"pasal_draft": JUMLAH_PASAL, "pasal_berdampak": JUMLAH_PASAL},
        "catatan": "Draft — wajib ditelaah analis.",
    }


def _ekspor_pov(client: TestClient, db: Session, fmt: str) -> bytes:
    draft = _dok(db, "RANCANGAN POJK REKAAN NOMOR HALAMAN POV", PeranDokumen.draft_kajian)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_laporan_pov(draft.id))

    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = client.post(f"/api/v1/ml/tanggapan/{draft.id}/ekspor", json={"format": fmt})
    assert resp.status_code == 200, resp.text
    _simpan_contoh(f"draft_tanggapan_pov_rekaan.{fmt}", resp.content)
    return resp.content


# ---------------------------------------------------------------------------
# Pemeriksa
# ---------------------------------------------------------------------------

def _periksa_pdf(content: bytes) -> None:
    assert content.startswith(b"%PDF-")
    reader = pypdf.PdfReader(io.BytesIO(content))
    total = len(reader.pages)
    assert total >= 3, f"data rekaan harus >= 3 halaman, didapat {total}"
    for n, page in enumerate(reader.pages, start=1):
        teks = " ".join((page.extract_text() or "").split())
        assert f"Halaman {n} dari {total}" in teks, f"halaman {n}: {teks[-200:]}"
        # Satu nomor halaman per halaman (tidak digambar ganda).
        assert len(re.findall(r"Halaman \d+ dari \d+", teks)) == 1
    # Kalimat FOOTER_URD tetap satu kali di akhir isi, tidak di setiap halaman.
    semua = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    assert semua.count(FOOTER_URD) == 1


def _periksa_docx(content: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        nama = z.namelist()
        footer_xml = [z.read(n).decode("utf-8") for n in nama if re.fullmatch(r"word/footer\d*\.xml", n)]
        body_xml = z.read("word/document.xml").decode("utf-8")
    assert footer_xml, "DOCX harus punya footer"
    # Setiap section merujuk footer default.
    jumlah_section = body_xml.count("<w:sectPr")
    assert jumlah_section >= 1
    assert body_xml.count('w:footerReference w:type="default"') >= jumlah_section
    for xml in footer_xml:
        assert re.search(r'w:instr="\s*PAGE\s*"', xml), "field PAGE tidak ada"
        assert re.search(r'w:instr="\s*NUMPAGES\s*"', xml), "field NUMPAGES tidak ada"
        assert "Halaman" in xml and "dari" in xml
        assert FOOTER_URD not in xml
    assert body_xml.count(FOOTER_URD) == 1


# ---------------------------------------------------------------------------
# Tes
# ---------------------------------------------------------------------------

def test_nh01_pdf_catatan_dinas_halaman_n_dari_m(client: TestClient, db_session: Session):
    _periksa_pdf(_ekspor_catatan_dinas(client, db_session, "pdf"))


def test_nh02_pdf_tanggapan_pov_halaman_n_dari_m(client: TestClient, db_session: Session):
    _periksa_pdf(_ekspor_pov(client, db_session, "pdf"))


def test_nh03_docx_catatan_dinas_footer_page_numpages(client: TestClient, db_session: Session):
    _periksa_docx(_ekspor_catatan_dinas(client, db_session, "docx"))


def test_nh04_docx_tanggapan_pov_footer_page_numpages(client: TestClient, db_session: Session):
    _periksa_docx(_ekspor_pov(client, db_session, "docx"))
