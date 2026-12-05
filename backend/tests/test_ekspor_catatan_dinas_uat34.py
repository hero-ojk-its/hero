"""
tests/test_ekspor_catatan_dinas_uat34.py
Temuan UAT Fase 3-4 No 3–6 (5 Des) pada ekspor Catatan Dinas (Fase 3) dan Draft Tanggapan PoV (Fase 4):
- No 3: pasal yang masih berisi usulan sistem ditandai + ringkasan "N dari M pasal telah ditanggapi analis".
- No 4: rekap penilaian temuan (Valid / Tidak Relevan / Belum Dinilai) + pernyataan "Draft / Rekomendasi".
- No 5: kutipan pasal & alasan tidak dipotong di tengah kalimat (potong_teks_di_batas_kalimat, batas 600).
- No 6: rujukan pembanding "Pasal N"; butir temuan PDF dibungkus KeepTogether, DOCX keep_together/keep_with_next.
Semua data REKAAN; layanan analisa diganti httpx.MockTransport.
"""
from datetime import date, datetime, timezone
import io
from types import SimpleNamespace
from typing import Any, Optional
import uuid

import docx
from fastapi.testclient import TestClient
import httpx
import pypdf
import pytest
from reportlab.platypus import KeepTogether, Paragraph
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models.analysis_result import AnalysisResult
from app.models.document import Document
from app.models.enums import JenisAnalisa, KlasifikasiAkses, ModeAnalisa, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.models.tanggapan_temuan import TanggapanTemuan
from app.routers.ml_gateway import get_ml_client
from app.schemas.tanggapan import TanggapanPovEksporIn
from app.services.catatan_dinas_export_service import (
    PERNYATAAN_DRAFT_HARMONISASI,
    ButirItem,
    CatatanDinasData,
    PasalGroupItem,
    TemuanItem,
    render_catatan_dinas_docx,
    susun_story_pdf,
)
from app.services.harmonisasi_export_service import (
    _format_nama_pembanding,
    format_rujukan_pasal,
    potong_teks_di_batas_kalimat,
    potong_teks_di_batas_kata,
)
from app.services.tanggapan_pov_export_service import (
    PENANDA_USULAN_SISTEM,
    PERNYATAAN_DRAFT_TANGGAPAN,
    build_tanggapan_pov_data,
    export_tanggapan_pov,
)
from app.services.tanggapan_service import kunci_temuan

PROFIL = "unit_rekaan_uat34"
CATATAN_LAYAR_POV = (
    "Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan "
    "disunting analis sebelum dikirim; keputusan final tetap kewenangan unit."
)
CATATAN_LAYAR_HARMONISASI = (
    "Draft / Rekomendasi — keluaran sistem bukan keputusan. Keputusan final "
    "tetap kewenangan Pengawas / unit terkait DPEA."
)
RINGKASAN_SEBAGIAN = (
    "1 dari 18 pasal telah ditanggapi analis. Pasal lainnya berisi usulan sistem yang belum ditinjau dan "
    "wajib ditelaah sebelum dokumen digunakan."
)
TEKS_ANALIS_3 = (
    "Tanggapan analis rekaan untuk Pasal 3: kami mengusulkan agar jangka waktu penyampaian laporan "
    "disesuaikan menjadi 30 hari kerja; rumusan ini ditulis utuh tanpa dipotong."
)


@pytest.fixture(autouse=True)
def pengaturan(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "ml_cache_enabled", True)
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


# ---------------------------------------------------------------------------
# Pembantu
# ---------------------------------------------------------------------------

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


def _dok(db: Session, judul: str = "RANCANGAN POJK REKAAN UAT34", **kw) -> Document:
    rnd = uuid.uuid4().hex[:10]
    data = dict(
        title=judul,
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_uat34_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.draft_kajian,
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


def _pasal_surat(n: int) -> list[dict[str, Any]]:
    return [
        {
            "pasal": f"Pasal {i}",
            "narasi": f"Pasal {i} mengatur ketentuan rekaan nomor {i}.",
            "usulan": f"Usulan sistem rekaan untuk Pasal {i}.",
            "temuan": None,
            "dasar": [],
        }
        for i in range(1, n + 1)
    ]


def _laporan(n_pasal: int = 18, catatan: Optional[str] = CATATAN_LAYAR_POV) -> dict[str, Any]:
    lap: dict[str, Any] = {
        "versi": "0.1-rekaan",
        "profil": {"id": PROFIL, "nama": "Unit Rekaan"},
        "surat": {
            "kepada": "Kepala Departemen Rekaan",
            "dari": "Analis Eksekutif Rekaan",
            "hal": "Tanggapan atas RANCANGAN POJK REKAAN UAT34",
            "pembuka": "Bersama ini kami sampaikan tanggapan rekaan berikut:",
            "butir": [
                {"nomor": 1, "judul": "Latar Belakang", "isi": "Draft rekaan terdiri atas 40 pasal."},
                {
                    "nomor": 2,
                    "judul": "Pokok Tanggapan",
                    "isi": f"Berdasarkan penelaahan rekaan, terdapat {n_pasal} pasal yang perlu mendapat tanggapan, yaitu:",
                    "pasal": _pasal_surat(n_pasal),
                },
            ],
            "penutup": "Demikian kami sampaikan.",
        },
        "pasal_berdampak": [],
    }
    if catatan is not None:
        lap["catatan"] = catatan
    return lap


def _doc_rekaan() -> Any:
    return SimpleNamespace(id=4242, title="RANCANGAN POJK REKAAN UAT34")


def _penanda_per_pasal(content: bytes) -> dict[str, bool]:
    """{"Pasal N": True bila paragraf tepat sesudah paragraf pasal itu adalah penanda usulan sistem}."""
    paragraf = [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]
    hasil: dict[str, bool] = {}
    for idx, teks in enumerate(paragraf):
        bagian = teks.split(" ", 2)
        if len(bagian) >= 3 and bagian[0].endswith(".") and bagian[1] == "Pasal" and "mengatur ketentuan rekaan" in teks:
            nama = "Pasal " + bagian[2].split(" ", 1)[0]
            berikut = paragraf[idx + 1] if idx + 1 < len(paragraf) else ""
            hasil[nama] = berikut == PENANDA_USULAN_SISTEM
    return hasil


# ---------------------------------------------------------------------------
# A. No 3 — penanda usulan sistem + ringkasan (Draft Tanggapan PoV)
# ---------------------------------------------------------------------------

def test_pov_18_pasal_1_diisi_analis_docx_dan_pdf():
    sudah = {"Pasal 3": TEKS_ANALIS_3}
    payload_docx = TanggapanPovEksporIn(format="docx")
    isi_docx, _, _, _ = export_tanggapan_pov(_doc_rekaan(), payload_docx, _laporan(), PROFIL, sudah)
    teks = _teks_docx(isi_docx)

    assert RINGKASAN_SEBAGIAN in teks
    assert teks.count(PENANDA_USULAN_SISTEM) == 17
    penanda = _penanda_per_pasal(isi_docx)
    assert len(penanda) == 18
    assert penanda.pop("Pasal 3") is False  # pasal yang diisi analis tanpa penanda
    assert all(penanda.values())
    assert TEKS_ANALIS_3 in teks  # teks analis utuh
    assert "Usulan sistem rekaan untuk Pasal 3." not in teks
    assert "[Tanggapan analis]" not in teks
    # ringkasan di awal butir Pokok Tanggapan (sebelum kalimat pembuka layanan analisa dan pasal a.)
    assert teks.index("Pokok Tanggapan") < teks.index(RINGKASAN_SEBAGIAN) < teks.index("Berdasarkan penelaahan rekaan")
    assert teks.index(RINGKASAN_SEBAGIAN) < teks.index("a. Pasal 1 mengatur")

    isi_pdf, _, _, _ = export_tanggapan_pov(_doc_rekaan(), TanggapanPovEksporIn(format="pdf"), _laporan(), PROFIL, sudah)
    teks_pdf = _teks_pdf(isi_pdf)
    assert RINGKASAN_SEBAGIAN in teks_pdf
    assert teks_pdf.count(PENANDA_USULAN_SISTEM) == 17
    assert _rata(TEKS_ANALIS_3) in teks_pdf


def test_pov_semua_pasal_diisi_tanpa_penanda():
    sudah = {f"Pasal {i}": f"Tanggapan analis rekaan lengkap untuk Pasal {i}." for i in range(1, 19)}
    for fmt, ekstrak in (("docx", _teks_docx), ("pdf", _teks_pdf)):
        isi, _, _, _ = export_tanggapan_pov(_doc_rekaan(), TanggapanPovEksporIn(format=fmt), _laporan(), PROFIL, sudah)
        teks = ekstrak(isi)
        assert "Seluruh 18 pasal telah ditanggapi analis." in teks, fmt
        assert PENANDA_USULAN_SISTEM not in teks, fmt
        assert "Pasal lainnya berisi usulan sistem" not in teks, fmt


def test_pov_struktur_penanda_dan_ringkasan():
    data = build_tanggapan_pov_data(_doc_rekaan(), TanggapanPovEksporIn(), _laporan(3), {"pasal 2": "Isi analis rekaan."})
    pokok = next(b for b in data.butir_items if b.pasal_groups is not None)
    assert pokok.catatan_awal == (
        "1 dari 3 pasal telah ditanggapi analis. Pasal lainnya berisi usulan sistem yang belum ditinjau dan "
        "wajib ditelaah sebelum dokumen digunakan."
    )
    assert [pg.penanda for pg in pokok.pasal_groups] == [PENANDA_USULAN_SISTEM, None, PENANDA_USULAN_SISTEM]
    # teks bebas layanan analisa tidak diubah
    assert pokok.paragraf_utama == "Berdasarkan penelaahan rekaan, terdapat 3 pasal yang perlu mendapat tanggapan, yaitu:"
    assert pokok.pasal_groups[0].kutipan_paragraf == "a. Pasal 1 mengatur ketentuan rekaan nomor 1. Usulan sistem rekaan untuk Pasal 1."

    # tanpa tanggapan analis sama sekali
    data0 = build_tanggapan_pov_data(_doc_rekaan(), TanggapanPovEksporIn(), _laporan(3), None)
    pokok0 = next(b for b in data0.butir_items if b.pasal_groups is not None)
    assert pokok0.catatan_awal.startswith("0 dari 3 pasal telah ditanggapi analis.")
    assert all(pg.penanda == PENANDA_USULAN_SISTEM for pg in pokok0.pasal_groups)


def test_pov_isian_analis_tidak_cocok_disebut_dalam_ringkasan():
    sudah = {"Pasal 2": "Isi analis rekaan.", "Pasal 99": "Pasal yang tidak ada di draft rekaan."}
    data = build_tanggapan_pov_data(_doc_rekaan(), TanggapanPovEksporIn(), _laporan(3), sudah)
    pokok = next(b for b in data.butir_items if b.pasal_groups is not None)
    assert pokok.catatan_awal.startswith("1 dari 3 pasal telah ditanggapi analis.")
    assert "1 isian tanggapan analis tidak dimuat" in pokok.catatan_awal


def _pasang_ml(handler) -> None:
    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_pov_angka_n_sama_dengan_versi_yang_diekspor(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    _pasang_ml(lambda request: httpx.Response(200, json=_laporan(2)))

    url_versi = f"/api/v1/ml/tanggapan/{draft.id}/versi"
    r1 = client.post(url_versi, json={"profil": PROFIL, "sudah": {"Pasal 1": "Tanggapan analis rekaan versi satu."}})
    assert r1.status_code == 201, r1.text
    r2 = client.post(url_versi, json={"profil": PROFIL, "sudah": {
        "Pasal 1": "Tanggapan analis rekaan versi dua.", "Pasal 2": "Tanggapan analis rekaan Pasal 2."}})
    assert r2.status_code == 201, r2.text

    riwayat = {v["nomor_versi"]: v["jumlah_pasal"] for v in client.get(f"{url_versi}?profil={PROFIL}").json()}
    assert riwayat == {1: 1, 2: 2}

    # Ekspor versi 1 (bukan isian terbaru): N = jumlah pasal ditanggapi versi 1
    resp = client.post(f"/api/v1/ml/tanggapan/{draft.id}/ekspor?profil={PROFIL}&versi=1", json={"format": "docx"})
    assert resp.status_code == 200, resp.text
    teks = _teks_docx(resp.content)
    assert f"{riwayat[1]} dari 2 pasal telah ditanggapi analis." in teks
    assert "Tanggapan analis rekaan versi satu." in teks
    assert "versi dua" not in teks
    assert teks.count(PENANDA_USULAN_SISTEM) == 1

    resp2 = client.post(f"/api/v1/ml/tanggapan/{draft.id}/ekspor?profil={PROFIL}&versi=2", json={"format": "pdf"})
    assert resp2.status_code == 200, resp2.text
    teks2 = _teks_pdf(resp2.content)
    assert f"Seluruh {riwayat[2]} pasal telah ditanggapi analis." in teks2
    assert PENANDA_USULAN_SISTEM not in teks2


# ---------------------------------------------------------------------------
# B. No 4 — pernyataan Draft / Rekomendasi (PoV) dan rekap penilaian (Catatan Dinas)
# ---------------------------------------------------------------------------

def test_pov_pernyataan_draft_rekomendasi_sama_dengan_layar():
    for fmt, ekstrak in (("docx", _teks_docx), ("pdf", _teks_pdf)):
        isi, _, _, _ = export_tanggapan_pov(_doc_rekaan(), TanggapanPovEksporIn(format=fmt), _laporan(2), PROFIL, None)
        teks = ekstrak(isi)
        assert _rata(CATATAN_LAYAR_POV) in teks, fmt
        assert "Keputusan final tetap kewenangan Pengawas / unit terkait." in teks, fmt  # FOOTER_URD tetap
        if fmt == "pdf":
            # letak: setelah blok identitas, sebelum kalimat pembuka
            assert teks.index("Tanggal") < teks.index("Draft / Rekomendasi") < teks.index("Bersama ini kami sampaikan")
        else:
            assert _urutan_docx(isi) == ["tabel_identitas", "pernyataan_draft", "pembuka"]
    # laporan tanpa catatan -> teks cadangan sama dengan catatan layanan analisa
    data = build_tanggapan_pov_data(_doc_rekaan(), TanggapanPovEksporIn(), _laporan(2, catatan=None), None)
    assert data.pernyataan_draft == PERNYATAAN_DRAFT_TANGGAPAN == CATATAN_LAYAR_POV


def _urutan_docx(content: bytes) -> list[str]:
    """Urutan elemen badan DOCX: tabel identitas, pernyataan Draft / Rekomendasi, kalimat pembuka."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph as ParagrafDocx

    d = docx.Document(io.BytesIO(content))
    urutan: list[str] = []
    for el in d.element.body.iterchildren():
        if el.tag.endswith("}tbl"):
            urutan.append("tabel_identitas")
            Table(el, d)  # memastikan elemen valid
        elif el.tag.endswith("}p"):
            teks = ParagrafDocx(el, d).text
            if teks.startswith("Draft / Rekomendasi"):
                urutan.append("pernyataan_draft")
            elif teks.startswith("Bersama ini kami sampaikan"):
                urutan.append("pembuka")
    return urutan


def _seed_harmonisasi(db: Session, doc: Document, payload: dict) -> None:
    db.add(AnalysisResult(
        document_id=doc.id,
        kind=JenisAnalisa.harmonisasi,
        mode=ModeAnalisa.deterministik,
        params_hash="params-uat34-" + uuid.uuid4().hex[:16],
        source_fingerprint=f"hash:{doc.file_hash}",
        result=payload,
        ml_version="1.0",
        duration_ms=10,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()


def _nilai(db: Session, doc: Document, temuan: dict, penilaian: str) -> None:
    db.add(TanggapanTemuan(
        document_id=doc.id,
        kunci_temuan=kunci_temuan(temuan),
        penilaian=penilaian,
        ringkasan_temuan={"id": temuan.get("id")},
    ))
    db.commit()


KUTIPAN_PANJANG = (
    "Bank wajib menyampaikan laporan pelaksanaan tata kelola kepada Otoritas Jasa Keuangan paling lambat "
    "30 hari kerja setelah akhir periode pelaporan. "
    "Laporan sebagaimana dimaksud memuat penilaian sendiri atas penerapan tata kelola, rencana tindak lanjut, "
    "dan hasil pemantauan atas rencana tindak lanjut periode sebelumnya. "
    "Dalam hal batas waktu penyampaian laporan jatuh pada hari libur, laporan disampaikan pada hari kerja "
    "berikutnya dengan menyertakan penjelasan tertulis mengenai keterlambatan tersebut. "
    "Otoritas Jasa Keuangan dapat meminta Bank untuk menyampaikan data dan informasi tambahan yang diperlukan "
    "dalam rangka penilaian atas laporan pelaksanaan tata kelola sebagaimana dimaksud dalam ketentuan ini serta "
    "melakukan pemeriksaan langsung terhadap kebenaran isi laporan yang disampaikan oleh Bank kepada Otoritas."
)


def test_catatan_dinas_rekap_penilaian_dan_pernyataan_draft(client: TestClient, db_session: Session):
    draft = _dok(db_session, judul="Draf Kajian Rekaan UAT34 Catatan Dinas")
    pembanding = _dok(db_session, judul="POJK Rekaan Pembanding UAT34", document_role=PeranDokumen.corpus_eksisting)
    t_valid = {"id": "t-1", "jenis": "konflik", "pasal_draft": "Pasal 1", "kutipan_draft": KUTIPAN_PANJANG,
               "pembanding": {"document_id": pembanding.id, "judul": "POJK Rekaan Pembanding",
                              "nomor": "50/POJK.04/2020", "pasal": "1"},
               "alasan": "Rumusan batas waktu berbeda.", "tingkat": "tinggi", "keyakinan": 0.9}
    t_tidak = {"id": "t-2", "jenis": "sama", "pasal_draft": "Pasal 2", "kutipan_draft": "Ketentuan rekaan singkat.",
               "pembanding": {"document_id": pembanding.id, "nomor": "50/POJK.04/2020", "pasal": "Pasal 12A"},
               "alasan": "Ketentuan identik.", "tingkat": "sedang", "keyakinan": 0.7}
    t_belum = {"id": "t-3", "jenis": "pasal_baru", "pasal_draft": "Pasal 3", "kutipan_draft": "Ketentuan baru rekaan.",
               "alasan": "Tidak ada padanan.", "tingkat": "rendah", "keyakinan": 0.5}
    t_tersaring = {"id": "t-4", "jenis": "konflik", "pasal_draft": "Pasal 4", "kutipan_draft": "Ketentuan rahasia rekaan.",
                   "pembanding": {"document_id": 999999, "nomor": "99", "pasal": "1"},
                   "alasan": "Ketentuan rahasia rekaan.", "tingkat": "tinggi", "keyakinan": 0.9}
    _seed_harmonisasi(db_session, draft, {"versi": "1.0", "catatan": CATATAN_LAYAR_HARMONISASI,
                                          "temuan": [t_valid, t_tidak, t_belum, t_tersaring]})
    _nilai(db_session, draft, t_valid, "valid")
    _nilai(db_session, draft, t_tidak, "tidak_relevan")
    _nilai(db_session, draft, t_tersaring, "valid")  # tersaring -> tidak tampil, tidak dihitung

    rekap = "Rekap penilaian analis: Valid: 1 · Tidak Relevan: 1 · Belum Dinilai: 1 (total 3 temuan)."
    url = f"/api/v1/documents/{draft.id}/harmonisasi/ekspor/catatan-dinas"
    for fmt, ekstrak in (("docx", _teks_docx), ("pdf", _teks_pdf)):
        resp = client.post(url, json={"format": fmt})
        assert resp.status_code == 200, resp.text
        teks = ekstrak(resp.content)
        assert rekap in teks, fmt
        assert "1 temuan tidak ditampilkan karena pembandingnya tidak dapat diakses." in teks, fmt
        assert _rata(CATATAN_LAYAR_HARMONISASI) in teks, fmt
        assert "Keputusan final tetap kewenangan Pengawas / unit terkait." in teks, fmt
        # rujukan pembanding "Pasal N"
        assert "POJK Rekaan Pembanding (Nomor 50/POJK.04/2020), Pasal 1." in teks, fmt
        assert "peraturan Nomor 50/POJK.04/2020, Pasal 12A." in teks, fmt
        assert "Pasal Pasal" not in teks, fmt
        # kutipan 600+ karakter dipotong di akhir kalimat
        assert "laporan disampaikan pada hari kerja berikutnya dengan menyertakan penjelasan tertulis mengenai keterlambatan tersebut. …" in teks, fmt
        assert "Otoritas Jasa Keuangan dapat meminta" not in teks, fmt
        assert "mengatur bahwa Ketentuan rekaan singkat." in teks, fmt


def test_catatan_dinas_pernyataan_cadangan_bila_catatan_kosong(db_session: Session):
    from app.schemas.catatan_dinas import CatatanDinasExportIn
    from app.services.catatan_dinas_export_service import build_catatan_dinas_data

    draft = _dok(db_session, judul="Draf Kajian Rekaan UAT34 Tanpa Catatan")
    data, _ = build_catatan_dinas_data(db_session, draft, CatatanDinasExportIn(), {"temuan": []})
    assert data.pernyataan_draft == PERNYATAAN_DRAFT_HARMONISASI == CATATAN_LAYAR_HARMONISASI
    butir_3 = data.butir_items[2]
    assert butir_3.catatan_awal is None  # tanpa temuan: tidak ada rekap


# ---------------------------------------------------------------------------
# C. No 5 — pemotongan kutipan di batas kalimat
# ---------------------------------------------------------------------------

def test_potong_teks_di_batas_kalimat():
    pendek = "Kalimat pendek tanpa titik akhir yang panjangnya jauh di bawah batas"
    assert potong_teks_di_batas_kalimat(pendek) == pendek
    tepat = ("x" * 599) + "."
    assert potong_teks_di_batas_kalimat(tepat) == tepat  # <= 600: utuh, tanpa "…"
    assert potong_teks_di_batas_kalimat(None) == ""
    assert potong_teks_di_batas_kalimat("   ") == ""

    hasil = potong_teks_di_batas_kalimat(KUTIPAN_PANJANG)
    assert len(KUTIPAN_PANJANG) > 600
    assert hasil.endswith("keterlambatan tersebut. …")
    assert len(hasil) <= 602

    # akhir butir bernomor ditandai ";" -> dipotong setelah ";"
    butir = "Bank wajib: " + " ".join(f"{h}. menyampaikan dokumen rekaan jenis {h} kepada pengawas;" for h in "abcdefghijklmn")
    hasil_butir = potong_teks_di_batas_kalimat(butir, 200)
    assert hasil_butir.endswith("pengawas; …")
    assert len(hasil_butir) <= 202
    assert " d. …" not in hasil_butir  # penomoran "d." bukan akhir kalimat

    # butir ayat "(n)" tanpa tanda baca akhir -> dipotong tepat sebelum ayat berikutnya
    ayat = " ".join(f"({i}) Ketentuan rekaan ayat {i} berlaku bagi seluruh penyelenggara terdaftar" for i in range(1, 12))
    hasil_ayat = potong_teks_di_batas_kalimat(ayat, 250)
    assert hasil_ayat.endswith("penyelenggara terdaftar …")
    assert len(hasil_ayat) <= 252

    # tanpa batas kalimat -> batas kata (perilaku potong_teks_di_batas_kata)
    tanpa_titik = " ".join(["ketentuan"] * 100)
    assert potong_teks_di_batas_kalimat(tanpa_titik, 100) == potong_teks_di_batas_kata(tanpa_titik, 100)
    assert potong_teks_di_batas_kalimat(tanpa_titik, 100).endswith("ketentuan…")

    # angka/singkatan bertitik tanpa spasi bukan akhir kalimat
    angka = "Modal disetor paling sedikit Rp1.000.000.000 " + " ".join(["rekaan"] * 40)
    assert "Rp1." not in potong_teks_di_batas_kalimat(angka, 120).split("…")[0][-5:]


KALIMAT_AWAL_POJK = (
    "Bank wajib menyusun rencana aksi keuangan berkelanjutan yang memuat sasaran, strategi, dan jadwal "
    "pelaksanaan untuk jangka pendek dan jangka menengah. "
    "Rencana aksi disusun berdasarkan prioritas masing-masing Bank dan disetujui oleh Direksi serta diketahui "
    "oleh Dewan Komisaris sebelum disampaikan kepada Otoritas Jasa Keuangan. "
    "Penyusunan rencana aksi dilakukan setiap tahun."
)
KALIMAT_RUJUKAN_POJK = (
    " Bank yang tidak menyampaikan rencana aksi sebagaimana dimaksud pada ayat (1) "
    "dikenai sanksi administratif berupa teguran dan kewajiban menyampaikan rencana perbaikan "
    "sebagaimana diatur dalam Pasal 5 ayat (2) huruf b yang wajib dipenuhi paling lama dua puluh hari kerja sejak "
    "tanggal surat teguran diterima oleh Bank yang bersangkutan beserta seluruh dokumen pendukung yang relevan "
    "bagi penilaian pengawas atas pelaksanaan rencana aksi tersebut."
)


def test_potong_kalimat_rujukan_ayat_bukan_awal_butir():
    teks = KALIMAT_AWAL_POJK + KALIMAT_RUJUKAN_POJK
    assert len(teks) > 600
    titik = len(KALIMAT_AWAL_POJK)
    assert 350 <= titik <= 450  # kalimat terakhir berakhir "." di sekitar karakter 400
    # rujukan "(1)" dan "(2)" berada sebelum batas 600, jadi dulu terpilih sebagai "awal butir" terakhir
    assert teks.index("ayat (1)") < 600 and teks.index("ayat (2)") < 600

    hasil = potong_teks_di_batas_kalimat(teks)
    assert hasil == KALIMAT_AWAL_POJK + " …"
    assert not hasil.endswith(("ayat …", "pada …", "Pasal 5 …"))


@pytest.mark.parametrize(
    "rujukan, harap_akhir",
    [
        ("sebagaimana dimaksud pada huruf a; dan", "pada huruf a; …"),
        ("sebagaimana dimaksud pada angka 1; atau", "pada angka 1; …"),
        ("dengan ketentuan sebagai berikut: a", "sebagai berikut: …"),
    ],
)
def test_potong_titik_koma_sesudah_huruf_angka_adalah_akhir_butir(rujukan, harap_akhir):
    awal = " ".join(["penyelenggara wajib menatausahakan dokumen rekaan"] * 9)  # ~450 karakter tanpa tanda baca
    teks = f"{awal} {rujukan} " + " ".join(["kewajiban lain yang berlaku bagi penyelenggara"] * 8)
    assert len(teks) > 600 and teks.index(rujukan) < 600
    hasil = potong_teks_di_batas_kalimat(teks)
    assert hasil.endswith(harap_akhir)
    assert hasil == teks[: teks.index(rujukan) + len(rujukan.split(";")[0].split(":")[0]) + 1] + " …"


@pytest.mark.parametrize("kata", ["ayat", "Huruf", "ANGKA", "pasal", "butir", "dan", "atau", "serta", "dengan", "pada", "dalam"])
def test_potong_nomor_sesudah_kata_rujukan_bukan_awal_butir(kata):
    awal = " ".join(["penyelenggara wajib menatausahakan dokumen rekaan"] * 9)
    teks = f"{awal} {kata} (2) " + " ".join(["kewajiban lain yang berlaku bagi penyelenggara"] * 8)
    # tanpa batas kalimat yang sah -> jatuh ke batas kata, bukan dipotong tepat sebelum "(2)"
    assert potong_teks_di_batas_kalimat(teks) == potong_teks_di_batas_kata(teks, 600)
    koma = f"{awal}, (2) " + " ".join(["kewajiban lain yang berlaku bagi penyelenggara"] * 8)
    assert potong_teks_di_batas_kalimat(koma) == potong_teks_di_batas_kata(koma, 600)


def test_potong_batas_kalimat_dini_tetap_dipakai():
    # Ayat (1) pendek lalu ayat (2) sangat panjang tanpa titik sebelum 600: dipotong sesudah ayat (1),
    # bukan di batas kata di tengah ayat (2).
    ayat_1 = "(1) Bank wajib menerapkan manajemen risiko secara efektif bagi seluruh kegiatan usaha."
    ayat_2 = " (2) Penerapan manajemen risiko sebagaimana dimaksud pada ayat (1) " + " ".join(
        ["mencakup pengawasan aktif Direksi dan Dewan Komisaris"] * 12
    ) + "."
    hasil = potong_teks_di_batas_kalimat(ayat_1 + ayat_2)
    assert hasil == ayat_1 + " …"


def test_potong_teks_di_batas_kata_tidak_berubah():
    teks = " ".join(["kata"] * 100)
    assert potong_teks_di_batas_kata(teks, 300).endswith("kata…")
    assert len(potong_teks_di_batas_kata(teks, 300)) <= 301


# ---------------------------------------------------------------------------
# D. No 6 — format rujukan "Pasal N" dan pemecahan halaman
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "mentah, harap",
    [
        ("1", "Pasal 1"),
        ("12A", "Pasal 12A"),
        ("Pasal 1", "Pasal 1"),
        ("pasal 1 ayat (2)", "Pasal 1 ayat (2)"),
        ("PASAL  7", "Pasal 7"),
        ("1 ayat (2)", "Pasal 1 ayat (2)"),
        ("Lampiran I", "Lampiran I"),
        ("Penjelasan Pasal 3", "Penjelasan Pasal 3"),
        ("", ""),
    ],
)
def test_format_rujukan_pasal(mentah, harap):
    assert format_rujukan_pasal(mentah) == harap


def test_format_nama_pembanding_awali_pasal_hanya_bila_diminta():
    pb = {"judul": "POJK Rekaan", "nomor": "50/POJK.04/2020", "pasal": "1"}
    assert _format_nama_pembanding(pb, awali_pasal=True) == "POJK Rekaan (Nomor 50/POJK.04/2020), Pasal 1"
    # bawaan (ekspor XLSX harmonisasi) tidak berubah
    assert _format_nama_pembanding(pb) == "POJK Rekaan (Nomor 50/POJK.04/2020), 1"
    assert _format_nama_pembanding({"nomor": "21", "pasal": "Pasal 14"}, awali_pasal=True) == "peraturan Nomor 21, Pasal 14"
    assert _format_nama_pembanding(None, pasal_fallback="3", awali_pasal=True) == "peraturan pembanding, Pasal 3"


def _data_cd_rekaan() -> CatatanDinasData:
    temuan = [
        TemuanItem(label_jenis="Kontradiktif", pembanding_str="POJK Rekaan, Pasal 1", alasan="Alasan rekaan.",
                   keyakinan_str="tinggi", penilaian_analis="Valid", catatan_analis=None),
        TemuanItem(label_jenis="Tumpang Tindih", pembanding_str=None, alasan="Alasan rekaan dua.",
                   keyakinan_str="sedang", penilaian_analis="Belum dinilai", catatan_analis=None),
    ]
    groups = [
        PasalGroupItem(pasal_label="a. Pasal 20", kutipan_paragraf="a. Pasal 20 mengatur bahwa rekaan.", temuan_items=temuan),
        PasalGroupItem(pasal_label="b. Pasal 21", kutipan_paragraf="b. Pasal 21 mengatur bahwa rekaan.", temuan_items=[],
                       penanda=PENANDA_USULAN_SISTEM),
    ]
    return CatatanDinasData(
        nomor_cd="CD-REKAAN", is_konsep=True, identitas_rows=[("Hal", "Rekaan")], kalimat_pembuka="Pembuka rekaan.",
        butir_items=[ButirItem(nomor=1, judul_butir="Tanggapan", paragraf_utama="Tanggapan rekaan:",
                               pasal_groups=groups, catatan_awal="Rekap rekaan.")],
        kalimat_penutup="Penutup rekaan.", penandatangan_jabatan="…", penandatangan_nama="…",
        penandatangan_nip="…", footer_urd="Footer rekaan.", pernyataan_draft="Draft / Rekomendasi — rekaan.",
    )


def _teks_flowable(f: Any) -> str:
    return f.getPlainText() if isinstance(f, Paragraph) else ""


def test_pdf_butir_temuan_dibungkus_keeptogether():
    story = susun_story_pdf(_data_cd_rekaan())
    kelompok = [f for f in story if isinstance(f, KeepTogether)]
    isi_kelompok = [[_teks_flowable(x) for x in k._content] for k in kelompok]

    # label pasal ikut dengan butir temuan pertamanya
    pertama = next(k for k in isi_kelompok if any(t.startswith("a. Pasal 20") for t in k))
    assert len(pertama) == 2 and pertama[1].startswith("i. Temuan Kontradiktif")
    assert "Penilaian analis: Valid" in pertama[1]
    # butir temuan kedua berdiri sendiri tetapi utuh (temuan + pembanding + penilaian analis)
    kedua = next(k for k in isi_kelompok if any(t.startswith("ii. Temuan") for t in k))
    assert len(kedua) == 1 and "Penilaian analis: Belum dinilai" in kedua[0]
    # pasal + penanda usulan sistem satu kelompok
    pasal_b = next(k for k in isi_kelompok if any(t.startswith("b. Pasal 21") for t in k))
    assert pasal_b[1] == PENANDA_USULAN_SISTEM

    # tidak ada paragraf temuan/pasal yang lepas dari KeepTogether
    lepas = [_teks_flowable(f) for f in story if isinstance(f, Paragraph)]
    assert not any(t.startswith(("a. Pasal", "b. Pasal", "i. Temuan", "ii. Temuan")) for t in lepas)


def test_docx_keep_together_dan_keep_with_next():
    d = docx.Document(io.BytesIO(render_catatan_dinas_docx(_data_cd_rekaan())))
    par = {p.text.split(" ", 2)[0] + " " + p.text.split(" ", 2)[1]: p for p in d.paragraphs if p.text.count(" ") >= 2}
    pasal_a = par["a. Pasal"]
    assert pasal_a.paragraph_format.keep_with_next is True
    assert pasal_a.paragraph_format.keep_together is True
    temuan_i = next(p for p in d.paragraphs if p.text.startswith("i. Temuan"))
    assert temuan_i.paragraph_format.keep_together is True
    pasal_b = par["b. Pasal"]
    assert pasal_b.paragraph_format.keep_with_next is True  # menempel ke penanda di bawahnya
    penanda = next(p for p in d.paragraphs if p.text == PENANDA_USULAN_SISTEM)
    assert all(r.italic for r in penanda.runs)
