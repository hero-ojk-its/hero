"""
tests/test_validasi_isi_regulasi.py
Validasi ISI unggahan manual (UAT DPEA 1.4 & 2.1): PDF yang jelas bukan dokumen peraturan ditolak
`bukan_dokumen_regulasi`, hasil pindaian diterima dengan peringatan, extract-metadata hanya memberi peringatan.
PDF sintetis (reportlab), data rekaan.
"""
import io
from typing import List

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.ingest_failure import IngestFailure
from app.services.catatan_dinas_export_service import CatatanDinasData, render_catatan_dinas_pdf
from app.services.isi_regulasi_service import (
    KODE_BUKAN_REGULASI,
    KODE_TEKS_TIDAK_TERBACA,
    PESAN_BUKAN_REGULASI,
    PESAN_TEKS_TIDAK_TERBACA,
    nilai_isi_pdf,
    nilai_isi_teks,
)

POJK = [
    "PERATURAN OTORITAS JASA KEUANGAN REPUBLIK INDONESIA",
    "NOMOR 1/POJK.01/2026",
    "TENTANG PENYELENGGARAAN LAYANAN DIGITAL REKAAN",
    "Menimbang: bahwa untuk menjaga ketahanan layanan digital rekaan perlu menetapkan peraturan ini.",
    "MEMUTUSKAN:",
    "BAB I KETENTUAN UMUM",
    "Pasal 1",
    "Dalam Peraturan ini yang dimaksud dengan penyelenggara adalah pihak rekaan yang menjalankan layanan.",
]
RANCANGAN = [
    "RANCANGAN PERATURAN OTORITAS JASA KEUANGAN TENTANG KETAHANAN SIBER REKAAN",
    "Pasal 1",
    "Dalam rancangan ini yang dimaksud dengan insiden adalah kejadian rekaan yang mengganggu layanan penyelenggara.",
    "Pasal 2",
    "Penyelenggara wajib menyampaikan laporan insiden kepada pengawas dalam jangka waktu yang ditentukan.",
]
SURAT_EDARAN = [
    "Yth. Direksi Penyelenggara Rekaan di tempat",
    "SURAT EDARAN OTORITAS JASA KEUANGAN",
    "TENTANG PELAPORAN LAYANAN REKAAN",
    "I. KETENTUAN UMUM",
    "Dalam surat edaran ini yang dimaksud dengan laporan adalah laporan rekaan yang disampaikan secara berkala.",
    "II. TATA CARA PELAPORAN",
    "Laporan disampaikan melalui sistem pelaporan rekaan paling lambat pada akhir bulan berikutnya.",
]
CATATAN_DINAS = [
    "CATATAN DINAS",
    "NOMOR CD-250/MS.141/2024",
    "Yth. : Kepala Departemen Rekaan",
    "Dari : Analis Eksekutif Rekaan",
    "Hal : Tanggapan atas usulan pelatihan rekaan",
    "Sehubungan dengan permintaan tanggapan atas usulan pelatihan, bersama ini kami sampaikan beberapa masukan berikut.",
    "Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.",
]
NOTA_DINAS = [
    "NOTA DINAS",
    "Nomor: ND-17/MS.14/2025",
    "Yth. Direktur Rekaan",
    "Perihal: Permintaan data rekaan",
    "Lampiran: satu berkas",
    "Bersama ini kami mohon bantuan unit kerja Saudara untuk menyampaikan data rekaan paling lambat akhir pekan ini.",
    "Atas kerja sama yang baik kami ucapkan terima kasih.",
]
RESEP = [
    "Resep Nasi Goreng Kampung Rekaan",
    "Bahan: dua piring nasi putih, tiga siung bawang merah, dua siung bawang putih, cabai, kecap manis dan telur.",
    "Cara memasak: tumis bumbu halus sampai harum, masukkan telur lalu aduk rata, tambahkan nasi dan kecap manis.",
    "Sajikan selagi hangat dengan kerupuk, irisan mentimun, dan acar. Rahasia-dapur-rekaan untuk empat porsi.",
]
FORM_KB = {"document_role": "corpus_eksisting", "access_classification": "publik"}
FORM_DRAFT = {"document_role": "draft_kajian", "access_classification": "non_publik"}


def _pdf(baris: List[str], halaman_kosong: int = 0) -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    y = 800
    for teks in baris:
        c.setFont("Helvetica", 8)
        c.drawString(40, y, teks)
        y -= 16
    c.showPage()
    for _ in range(halaman_kosong):
        c.rect(50, 50, 400, 600, fill=1)  # "gambar" pindaian tanpa teks
        c.showPage()
    c.save()
    return b.getvalue()


def _unggah(client: TestClient, berkas: dict, form: dict = FORM_KB) -> dict:
    r = client.post("/api/v1/ingest/upload-pdf", data=form,
                    files=[("files", (n, isi, "application/pdf")) for n, isi in berkas.items()])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def aktif(monkeypatch):
    monkeypatch.setattr(settings, "validasi_isi_regulasi", True)


# ---------------------------------------------------------------------------
# Aturan
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("baris", [POJK, RANCANGAN, SURAT_EDARAN], ids=["pojk", "rancangan", "surat_edaran"])
def test_v01_regulasi_lolos(baris):
    hasil = nilai_isi_pdf(_pdf(baris))
    assert hasil.kode is None and hasil.penanda


def test_v02_aturan_teks():
    assert nilai_isi_teks("\n".join(RESEP)).kode == KODE_BUKAN_REGULASI
    for kosong in (None, "", "SALINAN", "1 2 3 " * 100):
        assert nilai_isi_teks(kosong).kode == KODE_TEKS_TIDAK_TERBACA
    # huruf terpisah spasi (ekstraksi PDF) tetap dikenali
    isi = " dan ketentuan rekaan yang berlaku untuk penyelenggara dengan layanan digital" * 3
    assert nilai_isi_teks("P E R A T U R A N  B E R S A M A" + isi + "\nP a s a l 1").kode is None
    # abstrak/FAQ resmi tanpa Pasal: jenis khusus + nomor
    assert nilai_isi_teks("Abstrak Peraturan Otoritas Jasa Keuangan Nomor 7/POJK.05/2025" + isi).kode is None
    # frasa jenis saja, tanpa nomor dan struktur: bukan regulasi
    assert nilai_isi_teks("Artikel tentang peraturan lalu lintas" + isi).kode == KODE_BUKAN_REGULASI
    # teks panjang dari pemetaan font rusak: tidak bisa dinilai, jangan ditolak
    assert nilai_isi_teks("Xqzv Wrtp Kjhg Bvcx " * 100).kode == KODE_TEKS_TIDAK_TERBACA
    # PDF yang gagal diekstrak: tidak ditolak oleh pemeriksaan isi
    assert nilai_isi_pdf(b"bukan pdf").kode == KODE_TEKS_TIDAK_TERBACA


@pytest.mark.parametrize("baris", [CATATAN_DINAS, NOTA_DINAS], ids=["catatan_dinas", "nota_dinas"])
@pytest.mark.parametrize("form", [FORM_KB, FORM_DRAFT], ids=["kb", "draft"])
def test_v10_catatan_dan_nota_dinas_diterima(client: TestClient, db_session: Session, aktif, baris, form):
    """Dokumen internal DPEA tanpa Pasal diterima tanpa peringatan; pratinjau juga tanpa peringatan."""
    assert "pasal" not in " ".join(baris).lower()
    isi = _pdf(baris)
    rinci = _unggah(client, {"dinas.pdf": isi}, form)["details"][0]
    assert rinci["status"] == "success" and rinci["peringatan"] is None, rinci
    assert db_session.query(Document).count() == 1
    r = client.post("/api/v1/documents/extract-metadata", files={"file": ("dinas.pdf", isi, "application/pdf")})
    assert r.json()["peringatan_isi"] is None


def test_v11_aturan_dinas():
    isi = "\nBersama ini kami mohon bantuan unit kerja Saudara untuk menyampaikan data rekaan kepada kami pada akhir pekan ini." * 2
    # nomor saja + kop (kop surat berupa gambar sehingga frasanya tidak terbaca)
    assert nilai_isi_teks("Nomor CD-250/MS.141/2024\nYth. Kepala Rekaan" + isi).kode is None
    assert nilai_isi_teks("ND-3/D.02/MS.1/2023\nHal : Rekaan" + isi).kode is None
    # huruf kop terpisah spasi
    assert nilai_isi_teks("C A T A T A N  D I N A S\nY t h . Kepala" + isi).kode is None
    # tanpa kop, atau kop tanpa frasa/nomor dinas: bukan
    assert nilai_isi_teks("Cerita tentang nota dinas yang hilang" + isi).kode == KODE_BUKAN_REGULASI
    assert nilai_isi_teks("Yth. Bapak Rekaan\nPerihal: Undangan makan" + isi).kode == KODE_BUKAN_REGULASI


def test_v12_catatan_dinas_buatan_hero_lolos():
    """PDF dari perender Catatan Dinas HERO sendiri (kop resmi DPEA), isi tanpa Pasal."""
    data = CatatanDinasData(
        nomor_cd="CD-7/MS.14/2026", is_konsep=False,
        identitas_rows=[("Yth.", "Kepala Rekaan"), ("Dari", "Analis Rekaan"), ("Hal", "Masukan rekaan"), ("Tanggal", "1 Desember 2026")],
        kalimat_pembuka="Sehubungan dengan permintaan masukan, bersama ini kami sampaikan hal berikut untuk menjadi perhatian.",
        butir_items=[], kalimat_penutup="Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.",
        penandatangan_jabatan="Analis", penandatangan_nama="Nama Rekaan", penandatangan_nip="123",
        footer_urd="Dokumen rekaan", ai_footnote=None,
    )
    hasil = nilai_isi_pdf(render_catatan_dinas_pdf(data))
    assert hasil.kode is None and "kop dinas" in hasil.penanda


# ---------------------------------------------------------------------------
# upload-pdf
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("form", [FORM_KB, FORM_DRAFT], ids=["kb", "draft"])
@pytest.mark.parametrize("baris", [POJK, RANCANGAN, SURAT_EDARAN], ids=["pojk", "rancangan", "surat_edaran"])
def test_v03_regulasi_diterima_kb_dan_draft(client: TestClient, db_session: Session, aktif, baris, form):
    data = _unggah(client, {"naskah.pdf": _pdf(baris)}, form)
    assert data["success_count"] == 1, data
    assert data["details"][0]["status"] == "success" and data["details"][0]["peringatan"] is None
    assert db_session.query(Document).count() == 1


@pytest.mark.parametrize("form", [FORM_KB, FORM_DRAFT], ids=["kb", "draft"])
def test_v04_bukan_regulasi_ditolak_seperti_pdf_rusak(client: TestClient, db_session: Session, aktif, form):
    data = _unggah(client, {"resep.pdf": _pdf(RESEP), "rusak.pdf": b"%PDF-1.4 rusak rekaan"}, form)
    assert (data["success_count"], data["failed_count"]) == (0, 2)
    resep, rusak = data["details"]
    assert resep["reason_code"] == KODE_BUKAN_REGULASI and rusak["reason_code"] == "pdf_rusak"
    assert resep["error"] == PESAN_BUKAN_REGULASI
    assert resep["label_alasan"] == "Bukan dokumen peraturan"
    # bentuk sama persis: kunci dan kolom yang terisi
    assert {k for k, v in resep.items() if v is not None} == {k for k, v in rusak.items() if v is not None}

    assert db_session.query(Document).count() == 0
    f_resep, f_rusak = db_session.query(IngestFailure).order_by(IngestFailure.id).all()
    assert f_resep.reason_code == KODE_BUKAN_REGULASI and f_resep.id == resep["failure_id"]
    for kolom in ("failure_type", "is_retryable", "quarantine_path", "follow_up_status"):
        assert getattr(f_resep, kolom) == getattr(f_rusak, kolom), kolom
    # isi berkas tidak tercatat di mana pun
    tercatat = f_resep.message + str(f_resep.ingest_options) + "".join(str(a.detail) for a in db_session.query(AuditLog))
    assert "Rahasia-dapur" not in tercatat and "Rahasia-dapur" not in str(data)


def test_v05_pindaian_diterima_dengan_peringatan(client: TestClient, db_session: Session, aktif):
    data = _unggah(client, {"pindaian.pdf": _pdf([], halaman_kosong=2)})
    rinci = data["details"][0]
    assert data["success_count"] == 1 and rinci["status"] == "success" and rinci["reason_code"] is None
    assert rinci["peringatan"] == {"kode": KODE_TEKS_TIDAK_TERBACA, "pesan": PESAN_TEKS_TIDAK_TERBACA}
    assert db_session.query(Document).count() == 1


def test_v06_campuran_hanya_bukan_regulasi_ditolak(client: TestClient, db_session: Session, aktif):
    data = _unggah(client, {"a.pdf": _pdf(POJK), "b.pdf": _pdf(RESEP), "c.pdf": _pdf([], 1), "d.pdf": _pdf(SURAT_EDARAN)})
    assert [d["status"] for d in data["details"]] == ["success", "failed", "success", "success"]
    assert data["details"][1]["reason_code"] == KODE_BUKAN_REGULASI
    assert data["details"][2]["peringatan"]["kode"] == KODE_TEKS_TIDAK_TERBACA
    assert db_session.query(Document).count() == 3


def test_v07_unggahan_bukan_manual_tidak_diperiksa(client: TestClient, aktif):
    """Dokumen dari scraping/sinkron (job_type lain) di luar cakupan validasi isi."""
    data = _unggah(client, {"faq.pdf": _pdf(RESEP)}, {**FORM_KB, "job_type": "scraping"})
    assert data["success_count"] == 1, data


def test_v08_setting_nonaktif_perilaku_lama(client: TestClient, db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "validasi_isi_regulasi", False)
    data = _unggah(client, {"resep.pdf": _pdf(RESEP), "pindaian.pdf": _pdf([], 1)})
    assert data["success_count"] == 2 and [d["peringatan"] for d in data["details"]] == [None, None]
    assert db_session.query(Document).count() == 2
    r = client.post("/api/v1/documents/extract-metadata", files={"file": ("resep.pdf", _pdf(RESEP), "application/pdf")})
    assert r.status_code == 200 and r.json()["peringatan_isi"] is None


# ---------------------------------------------------------------------------
# extract-metadata
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["/api/v1/documents/extract-metadata", "/api/v1/ingest/extract-metadata"])
def test_v09_extract_metadata_hanya_memperingatkan(client: TestClient, aktif, url):
    for isi, harap in ((_pdf(RESEP), KODE_BUKAN_REGULASI), (_pdf([], 1), KODE_TEKS_TIDAK_TERBACA), (_pdf(POJK), None)):
        r = client.post(url, files={"file": ("naskah.pdf", isi, "application/pdf")})
        assert r.status_code == 200, r.text
        assert r.json()["peringatan_isi"] == harap
    assert r.json()["regulation_number"] == "1/POJK.01/2026"  # metadata lama tetap terisi
