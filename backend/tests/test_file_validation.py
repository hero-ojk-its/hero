import io
import zipfile

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

from app.models.document import Document
from app.services.file_validation import (
    PESAN_ISI_PROGRAM,
    PESAN_PDF_TIDAK_AMAN,
    FileFingerprint,
    FileRejectCode,
    FileValidationError,
    _PemeriksaKeamananPdf,
    fingerprint,
    sanitize_filename,
    validate_pdf,
)
from tests.conftest import make_pdf


def test_sanitize_filename_t24():
    """T24: sanitize_filename('..\\..\\a b/Peraturan  OJK*?.PDF') menghasilkan basename aman berakhiran .pdf."""
    raw_name = "..\\..\\a b/Peraturan  OJK*?.PDF"
    clean = sanitize_filename(raw_name)

    assert ".." not in clean
    assert "/" not in clean
    assert "\\" not in clean
    assert "*" not in clean
    assert "?" not in clean
    assert clean.lower().endswith(".pdf")
    assert "Peraturan OJK.PDF" in clean or "Peraturan OJK.pdf" in clean


def test_sanitize_filename_edge_cases():
    """Uji kasus batas untuk sanitize_filename."""
    assert sanitize_filename("") == "dokumen.pdf"
    assert sanitize_filename(None) == "dokumen.pdf"
    assert sanitize_filename("   ") == "dokumen.pdf"
    assert sanitize_filename("....pdf") == "dokumen.pdf"
    assert sanitize_filename("test document.pdf") == "test document.pdf"
    assert sanitize_filename("spasi   banyak   banget.pdf") == "spasi banyak banget.pdf"


def test_validate_pdf_success():
    """Validasi PDF valid berhasil tanpa exception."""
    pdf_bytes = make_pdf("UU No 1 Tahun 2026")
    validate_pdf("uu_1_2026.pdf", pdf_bytes, max_bytes=10 * 1024 * 1024)


def test_validate_pdf_non_pdf_extension():
    """Validasi ekstensi selain .pdf gagal dengan format_tidak_didukung."""
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("document.txt", b"plain text", max_bytes=1024)
    assert exc_info.value.code == FileRejectCode.format_tidak_didukung
    assert "Hanya berkas PDF yang diterima" in exc_info.value.message


def test_validate_pdf_empty_content():
    """Validasi berkas 0 byte gagal dengan berkas_kosong."""
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("empty.pdf", b"", max_bytes=1024)
    assert exc_info.value.code == FileRejectCode.berkas_kosong
    assert "kosong" in exc_info.value.message


def test_validate_pdf_exceed_max_bytes():
    """Validasi ukuran melebihi batas gagal dengan ukuran_melebihi_batas."""
    pdf_bytes = make_pdf("a" * 2000)
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("large.pdf", pdf_bytes, max_bytes=500)
    assert exc_info.value.code == FileRejectCode.ukuran_melebihi_batas
    assert "melebihi batas maksimal" in exc_info.value.message


def test_validate_pdf_invalid_header():
    """Berkas berekstensi .pdf tetapi tanpa header %PDF- gagal dengan format_tidak_didukung."""
    fake_pdf = b"INI BUKAN PDF SAMA SEKALI"
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("fake.pdf", fake_pdf, max_bytes=1024 * 1024)
    assert exc_info.value.code == FileRejectCode.format_tidak_didukung
    assert "bukan PDF yang valid" in exc_info.value.message


def test_fingerprint():
    """Penghitungan fingerprint SHA-256 dan ukuran berkas akurat."""
    data = b"isi berkas dokumen regulasi"
    fp = fingerprint(data)
    assert isinstance(fp, FileFingerprint)
    assert fp.size_bytes == len(data)
    assert len(fp.sha256) == 64


# ============================================================================
# Isi berkas berupa program/arsip dan PDF berisi aksi berbahaya
# ============================================================================

BATAS = 10 * 1024 * 1024


def _kamus(**isi) -> DictionaryObject:
    return DictionaryObject({NameObject(f"/{k}"): v for k, v in isi.items()})


def _aksi(jenis: str, **isi) -> DictionaryObject:
    return _kamus(Type=NameObject("/Action"), S=NameObject(f"/{jenis}"), **isi)


def _luncurkan() -> DictionaryObject:
    return _aksi("Launch", F=TextStringObject("cmd.exe"))


def _penulis() -> PdfWriter:
    penulis = PdfWriter()
    penulis.add_blank_page(width=200, height=200)
    return penulis


def _bytes(penulis: PdfWriter) -> bytes:
    aliran = io.BytesIO()
    penulis.write(aliran)
    return aliran.getvalue()


def _pdf_katalog(**isi) -> bytes:
    penulis = _penulis()
    penulis.root_object.update(_kamus(**isi))
    return _bytes(penulis)


def _pdf_anotasi(*anotasi: DictionaryObject) -> bytes:
    penulis = _penulis()
    penulis.pages[0][NameObject("/Annots")] = ArrayObject([penulis._add_object(a) for a in anotasi])
    return _bytes(penulis)


def _pdf_sisipan(nama: str, isi: bytes, kompresi: bool = False) -> bytes:
    penulis = _penulis()
    sisipan = penulis.add_attachment(nama, isi)
    if kompresi:
        ef = sisipan.pdf_object["/EF"]
        ef[NameObject("/F")] = penulis._add_object(ef["/F"].flate_encode())
    return _bytes(penulis)


def _zip(nama: str = "word/document.xml") -> bytes:
    aliran = io.BytesIO()
    with zipfile.ZipFile(aliran, "w") as arsip:
        arsip.writestr(nama, "<rekaan/>")
    return aliran.getvalue()


def _exe_polyglot() -> bytes:
    """Berkas berawalan MZ dengan %PDF-1.4 di byte 200."""
    return b"MZ".ljust(200, b"\x00") + make_pdf("isi rekaan")


def _kode_tolak(isi: bytes) -> FileRejectCode:
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("laporan.pdf", isi, BATAS)
    return exc_info.value.code


@pytest.mark.parametrize(
    "isi",
    [
        pytest.param(_exe_polyglot(), id="exe_polyglot"),
        pytest.param(b"\x7fELF\x02\x01\x01" + b"\x00" * 64, id="elf"),
        pytest.param(b"#!/bin/sh\necho rekaan\n", id="skrip"),
        pytest.param(_zip(), id="docx_zip"),
        pytest.param(_zip() + make_pdf("isi rekaan"), id="zip_polyglot"),
    ],
)
def test_isi_program_atau_arsip_ditolak(isi):
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("laporan.pdf", isi, BATAS)
    assert exc_info.value.code == FileRejectCode.format_tidak_didukung
    assert exc_info.value.message == PESAN_ISI_PROGRAM


def test_open_action_launch_ditolak():
    with pytest.raises(FileValidationError) as exc_info:
        validate_pdf("laporan.pdf", _pdf_katalog(OpenAction=_luncurkan()), BATAS)
    assert exc_info.value.code == FileRejectCode.pdf_tidak_aman
    assert exc_info.value.message == PESAN_PDF_TIDAK_AMAN


def test_anotasi_link_launch_ditolak():
    isi = _pdf_anotasi(_kamus(Subtype=NameObject("/Link"), A=_luncurkan()))
    assert _kode_tolak(isi) == FileRejectCode.pdf_tidak_aman


def test_launch_di_aa_katalog_halaman_dan_anotasi_ditolak():
    penulis = _penulis()
    penulis.pages[0][NameObject("/AA")] = _kamus(O=_luncurkan())
    for isi in (
        _pdf_katalog(AA=_kamus(WC=_luncurkan())),
        _bytes(penulis),
        _pdf_anotasi(_kamus(Subtype=NameObject("/Widget"), AA=_kamus(U=_luncurkan()))),
    ):
        assert _kode_tolak(isi) == FileRejectCode.pdf_tidak_aman


def test_launch_lewat_next_dan_nama_disamarkan_ditolak():
    berantai = _aksi("URI", Next=ArrayObject([_aksi("Named"), _luncurkan()]))
    assert _kode_tolak(_pdf_katalog(OpenAction=berantai)) == FileRejectCode.pdf_tidak_aman

    samar = _pdf_katalog(OpenAction=_luncurkan()).replace(b"/Launch", b"/L#61unch")
    assert b"/L#61unch" in samar
    assert _kode_tolak(samar) == FileRejectCode.pdf_tidak_aman


def test_next_berputar_tidak_menggantung():
    penulis = _penulis()
    aksi = _aksi("Named")
    rujukan = penulis._add_object(aksi)
    aksi[NameObject("/Next")] = rujukan
    penulis.root_object[NameObject("/OpenAction")] = rujukan
    assert validate_pdf("laporan.pdf", _bytes(penulis), BATAS).jumlah_halaman == 1


@pytest.mark.parametrize("nama", ["setup.exe", "SETUP.EXE", "setup.exe. ", "skrip.js"])
def test_sisipan_bernama_program_ditolak(nama):
    assert _kode_tolak(_pdf_sisipan(nama, b"isi rekaan")) == FileRejectCode.pdf_tidak_aman


@pytest.mark.parametrize("kompresi", [False, True])
def test_sisipan_txt_berisi_program_ditolak(kompresi):
    isi = _pdf_sisipan("data.txt", b"MZ" + b"\x00" * 5000, kompresi)
    assert _kode_tolak(isi) == FileRejectCode.pdf_tidak_aman


def test_sisipan_di_cabang_pohon_nama_ditolak():
    """Pohon /EmbeddedFiles bercabang (/Kids), seperti pada PDF dengan banyak sisipan."""
    penulis = _penulis()
    penulis.add_attachment("setup.exe", b"isi rekaan")
    pohon = penulis.root_object["/Names"]["/EmbeddedFiles"]
    daun = penulis._add_object(_kamus(Names=pohon["/Names"]))
    penulis.root_object["/Names"][NameObject("/EmbeddedFiles")] = _kamus(Kids=ArrayObject([daun]))
    assert _kode_tolak(_bytes(penulis)) == FileRejectCode.pdf_tidak_aman


def test_anotasi_file_attachment_program_ditolak():
    spesifikasi = _kamus(Type=NameObject("/Filespec"), F=TextStringObject("setup.exe"))
    isi = _pdf_anotasi(_kamus(Subtype=NameObject("/FileAttachment"), FS=spesifikasi))
    assert _kode_tolak(isi) == FileRejectCode.pdf_tidak_aman


@pytest.mark.parametrize(
    "nama, isi",
    [
        ("lampiran.xlsx", _zip("xl/workbook.xml")),
        ("lampiran.docx", _zip()),
        ("lampiran.pdf", make_pdf("lampiran rekaan")),
        ("gambar.png", b"\x89PNG\r\n\x1a\n"),
    ],
)
def test_sisipan_dokumen_biasa_diterima(nama, isi):
    assert validate_pdf("laporan.pdf", _pdf_sisipan(nama, isi), BATAS).jumlah_halaman == 1


def test_sisipan_xlsx_berisi_exe_dan_arsip_zip_ditolak():
    assert _kode_tolak(_pdf_sisipan("lampiran.xlsx", b"MZ rekaan")) == FileRejectCode.pdf_tidak_aman
    assert _kode_tolak(_pdf_sisipan("arsip.zip", _zip())) == FileRejectCode.pdf_tidak_aman


def test_javascript_diterima_dan_dicatat_tanpa_isi(caplog):
    aksi = _aksi("JavaScript", JS=TextStringObject("app.alert('rahasia rekaan')"))
    with caplog.at_level("INFO", logger="hero"):
        assert validate_pdf("laporan.pdf", _pdf_katalog(OpenAction=aksi), BATAS).jumlah_halaman == 1
    assert "JavaScript" in caplog.text
    assert "rahasia rekaan" not in caplog.text


def test_pdf_sah_tetap_diterima():
    biasa = _bytes(_penulis())
    assert validate_pdf("laporan.pdf", biasa, BATAS).terproteksi is False
    assert validate_pdf("laporan.pdf", b"\r\n\x00sampah" + biasa, BATAS).jumlah_halaman == 1

    penulis = _penulis()
    penulis.encrypt(user_password="", owner_password="pemilik")
    assert validate_pdf("laporan.pdf", _bytes(penulis), BATAS).terproteksi is True


def test_pdf_terproteksi_pemilik_tetap_diperiksa():
    penulis = _penulis()
    penulis.add_attachment("data.txt", b"MZ rekaan")
    penulis.encrypt(user_password="", owner_password="pemilik")
    assert _kode_tolak(_bytes(penulis)) == FileRejectCode.pdf_tidak_aman


def test_objek_rusak_diterima_tetapi_tidak_menutupi_launch(monkeypatch, caplog):
    """Galat penelusuran tidak menolak berkas, dan objek lain tetap diperiksa."""
    asli = _PemeriksaKeamananPdf._simpul_aksi

    def rusak(self, obj, antrean):
        aksi = obj.get_object() if obj is not None else None
        if aksi is not None and aksi.get("/S") == "/Rusak":
            raise ValueError("isi rahasia rekaan")
        return asli(self, obj, antrean)

    rusak.__name__ = "_simpul_aksi"
    monkeypatch.setattr(_PemeriksaKeamananPdf, "_simpul_aksi", rusak)

    with caplog.at_level("INFO", logger="hero"):
        assert validate_pdf("laporan.pdf", _pdf_katalog(OpenAction=_aksi("Rusak")), BATAS).jumlah_halaman == 1
    assert "ValueError" in caplog.text
    assert "isi rahasia rekaan" not in caplog.text

    campur = _pdf_katalog(OpenAction=_aksi("Rusak"), AA=_kamus(WC=_luncurkan()))
    assert _kode_tolak(campur) == FileRejectCode.pdf_tidak_aman


def test_bentuk_objek_tak_terduga_diterima():
    """Isi katalog dengan jenis objek yang keliru tidak membuat PDF ditolak."""
    isi = _pdf_katalog(OpenAction=NumberObject(1), AA=ArrayObject(), Names=TextStringObject("x"))
    assert validate_pdf("laporan.pdf", isi, BATAS).jumlah_halaman == 1


@pytest.mark.parametrize(
    "isi, kode, label",
    [
        (_exe_polyglot(), "format_tidak_didukung", "Format tidak didukung"),
        (_pdf_katalog(OpenAction=_luncurkan()), "pdf_tidak_aman", "PDF tidak aman"),
    ],
    ids=["exe_polyglot", "launch"],
)
def test_unggah_manual_ditolak_dan_masuk_antrean(client, db_session, isi, kode, label):
    """Jalur API: respons unggah dan antrean kegagalan memuat kode yang benar, tanpa dokumen tersimpan."""
    resp = client.post(
        "/api/v1/ingest/upload-pdf",
        files=[("files", ("laporan.pdf", isi, "application/pdf"))],
        data={"access_classification": "publik", "document_role": "corpus_eksisting"},
    )
    assert resp.status_code == 200, resp.text
    hasil = resp.json()
    assert hasil["failed_count"] == 1
    assert hasil["details"][0]["reason_code"] == kode
    assert hasil["details"][0]["label_alasan"] == label

    gagal = client.get(f"/api/v1/ingest/failures?job_id={hasil['job_id']}").json()["items"]
    assert len(gagal) == 1
    assert gagal[0]["reason_code"] == kode
    assert gagal[0]["failure_type"] == "format_tidak_didukung"
    assert gagal[0]["is_retryable"] is False
    assert gagal[0]["quarantine_path"] is None
    assert db_session.query(Document).count() == 0
