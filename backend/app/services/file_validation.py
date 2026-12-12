"""
app/services/file_validation.py
Layanan validasi format berkas PDF, sanitasi nama berkas, dan penghitungan fingerprint (SHA-256 + ukuran).
"""
import enum
import hashlib
import io
import logging
import os
import re
import unicodedata
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, StreamObject

logger = logging.getLogger("hero")

# Format (ekstensi tanpa titik, huruf kecil) yang diterima validate_pdf; dibuka ke frontend lewat
# GET /api/v1/konfigurasi (`unggah.format_diterima`).
FORMAT_UNGGAH_DITERIMA: tuple[str, ...] = ("pdf",)

TANDA_ZIP = b"PK\x03\x04"  # termasuk .docx/.xlsx/.jar

# Tanda awal berkas program, skrip, atau arsip. Berkas .pdf yang diawali salah satunya ditolak walaupun memuat
# %PDF- setelahnya (polyglot); dipakai juga untuk isi berkas yang disisipkan di dalam PDF.
TANDA_BUKAN_PDF: tuple[bytes, ...] = (
    b"MZ",  # program Windows (.exe/.dll)
    b"\x7fELF",  # program Linux
    b"#!",  # skrip
    b"\xca\xfe\xba\xbe",  # Java class / macOS universal
    b"\xfe\xed\xfa\xce",  # macOS (Mach-O)
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    TANDA_ZIP,
    b"Rar!",
    b"7z\xbc\xaf\x27\x1c",
)

# Ekstensi berkas program/skrip yang tidak boleh disisipkan di dalam PDF.
EKSTENSI_PROGRAM: tuple[str, ...] = (
    ".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".vbs", ".js", ".jar", ".sh", ".app", ".apk",
)

# Dokumen Office modern memang berformat ZIP, sehingga TANDA_ZIP wajar untuk sisipan berekstensi ini.
EKSTENSI_DOKUMEN_ZIP: tuple[str, ...] = (".docx", ".xlsx", ".pptx")

PESAN_ISI_PROGRAM = "Isi berkas adalah program atau arsip, bukan PDF, meskipun berekstensi .pdf."
PESAN_PDF_TIDAK_AMAN = (
    "PDF memuat perintah untuk menjalankan program atau menyisipkan berkas program, sehingga ditolak demi keamanan."
)


class FileRejectCode(str, enum.Enum):
    format_tidak_didukung = "format_tidak_didukung"  # ekstensi bukan .pdf, isi program/arsip, ATAU header bukan %PDF-
    berkas_kosong = "berkas_kosong"
    ukuran_melebihi_batas = "ukuran_melebihi_batas"
    pdf_rusak = "pdf_rusak"
    pdf_terenkripsi = "pdf_terenkripsi"
    pdf_tidak_aman = "pdf_tidak_aman"  # memuat aksi /Launch atau sisipan berkas program
    bukan_dokumen_regulasi = "bukan_dokumen_regulasi"  # isi terbaca tetapi tanpa penanda regulasi (unggah manual)


class FileValidationError(Exception):
    def __init__(self, code: FileRejectCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class FileFingerprint:
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class PdfInfo:
    terproteksi: bool
    jumlah_halaman: int


def sanitize_filename(name: str, max_len: int = 150) -> str:
    """
    Sanitasi nama berkas:
    - Mengambil basename saja (menghapus komponen folder / path traversal).
    - Normalisasi Unicode NFKD -> ASCII (menghapus aksen/karakter non-ASCII).
    - Hanya mengizinkan karakter [A-Za-z0-9._ -].
    - Mengubah spasi beruntun menjadi spasi tunggal dan melakukan strip.
    - Memotong panjang nama hingga max_len dengan tetap mempertahankan ekstensi .pdf.
    - Mengembalikan 'dokumen.pdf' jika hasil pembersihan kosong.
    """
    if not name or not isinstance(name, str):
        return "dokumen.pdf"

    # 1. Ambil basename (tangani pemisah slash Unix / dan Windows \)
    clean_name = name.replace("\\", "/").rstrip("/").split("/")[-1]
    clean_name = os.path.basename(clean_name)

    # 2. Normalisasi Unicode NFKD ke ASCII
    normalized = unicodedata.normalize("NFKD", clean_name).encode("ascii", "ignore").decode("ascii")

    # 3. Filter hanya karakter yang diizinkan: [A-Za-z0-9._ -()]
    filtered = "".join(c for c in normalized if c.isalnum() or c in "._- ()")

    # 4. Ganti spasi beruntun menjadi spasi tunggal dan strip
    collapsed = re.sub(r"\s+", " ", filtered).strip()

    # Hapus titik dan spasi di awal/akhir
    collapsed = collapsed.strip(". ")

    if not collapsed or collapsed.lower() == "pdf":
        return "dokumen.pdf"

    # Pastikan ekstensi .pdf dipertahankan dengan benar
    if not collapsed.lower().endswith(".pdf"):
        collapsed = f"{collapsed}.pdf"

    # Potong panjang jika melebihi max_len dengan mempertahankan akhiran .pdf
    if len(collapsed) > max_len:
        suffix = ".pdf"
        stem_max_len = max_len - len(suffix)
        stem = collapsed[:-4][:stem_max_len].rstrip(". ")
        if not stem:
            return "dokumen.pdf"
        collapsed = f"{stem}{suffix}"

    return collapsed


def lepas_pembaca_pdf(reader: Optional[PdfReader], aliran: io.BytesIO) -> None:
    """
    Lepas isi berkas yang dipegang pypdf. Objek PdfReader saling merujuk (siklus), sehingga tanpa ini isi berkas
    utuh tetap di memori sampai garbage collector kebetulan berjalan.
    """
    try:
        if reader is not None:
            reader.close()
    except Exception:
        pass
    aliran.close()


def _nilai(obj: Any) -> Any:
    """Isi objek PDF; rujukan tidak langsung diikuti (`DictionaryObject.get` mengembalikannya apa adanya)."""
    return obj.get_object() if isinstance(obj, IndirectObject) else obj


def _awal_isi_sisipan(aliran_pdf: StreamObject, panjang: int = 16) -> bytes:
    """
    Beberapa byte pertama berkas sisipan. Kompresi Flate (yang lazim) dibuka sebagian saja: sisipan besar tidak
    memakan memori dan tidak lolos karena melampaui batas dekompresi pypdf.
    """
    saring = _nilai(aliran_pdf.get("/Filter"))
    if isinstance(saring, ArrayObject) and len(saring) == 1:
        saring = _nilai(saring[0])
    if saring == "/FlateDecode":
        try:
            return zlib.decompressobj().decompress(aliran_pdf._data, panjang)
        except zlib.error:
            pass  # biarkan pypdf mencoba memulihkannya
    return aliran_pdf.get_data()[:panjang]


class _PemeriksaKeamananPdf:
    """
    Mencari aksi /Launch dan sisipan berkas program pada katalog, halaman, dan anotasi (tanpa membaca isi halaman).
    Galat ditahan per objek: objek yang rusak dilewati dan dicatat di `galat`, objek lain tetap diperiksa.
    """

    def __init__(self) -> None:
        self.ada_javascript = False
        self.galat: list[str] = []
        self._dilihat: set[tuple[str, int, int]] = set()  # (jenis, rujukan) yang sudah diperiksa

    def berbahaya(self, reader: PdfReader) -> bool:
        return self._coba(self._katalog, reader) or any(
            self._coba(self._halaman, reader, i) for i in range(len(reader.pages))
        )

    def _coba(self, periksa: Callable[..., bool], *args: Any) -> bool:
        try:
            return periksa(*args)
        except Exception as exc:
            self.galat.append(type(exc).__name__)
            return False

    def _telusuri(self, obj: Any, periksa: Callable[[Any, list], bool]) -> bool:
        """Periksa `obj` dan semua objek lanjutan yang ditambahkan `periksa` ke antrean, tanpa berputar-putar."""
        antrean = [obj]
        while antrean:
            rujukan = antrean.pop()
            if isinstance(rujukan, IndirectObject):
                kunci = (periksa.__name__, rujukan.idnum, rujukan.generation)
                if kunci in self._dilihat:
                    continue
                self._dilihat.add(kunci)
            if self._coba(periksa, rujukan, antrean):
                return True
        return False

    def _katalog(self, reader: PdfReader) -> bool:
        katalog = reader.root_object
        return (
            self._coba(self._aksi, katalog.get("/OpenAction"))
            or self._coba(self._aksi_tambahan, katalog.get("/AA"))
            or self._coba(self._nama, katalog.get("/Names"))
        )

    def _nama(self, obj: Any) -> bool:
        nama = _nilai(obj)
        if not isinstance(nama, DictionaryObject):
            return False
        if "/JavaScript" in nama:
            self.ada_javascript = True
        return self._telusuri(nama.get("/EmbeddedFiles"), self._simpul_sisipan)

    def _halaman(self, reader: PdfReader, indeks: int) -> bool:
        halaman = reader.pages[indeks]
        if self._coba(self._aksi_tambahan, halaman.get("/AA")):
            return True
        anotasi = _nilai(halaman.get("/Annots"))
        return isinstance(anotasi, ArrayObject) and any(self._coba(self._anotasi, a) for a in anotasi)

    def _anotasi(self, obj: Any) -> bool:
        anotasi = _nilai(obj)
        if not isinstance(anotasi, DictionaryObject):
            return False
        if self._coba(self._aksi, anotasi.get("/A")) or self._coba(self._aksi_tambahan, anotasi.get("/AA")):
            return True
        return _nilai(anotasi.get("/Subtype")) == "/FileAttachment" and self._sisipan(anotasi.get("/FS"))

    def _aksi_tambahan(self, obj: Any) -> bool:
        """/AA: kamus peristiwa -> aksi."""
        kamus = _nilai(obj)
        return isinstance(kamus, DictionaryObject) and any(self._coba(self._aksi, a) for a in kamus.values())

    def _aksi(self, obj: Any) -> bool:
        return self._telusuri(obj, self._simpul_aksi)

    def _simpul_aksi(self, obj: Any, antrean: list) -> bool:
        aksi = _nilai(obj)
        if not isinstance(aksi, DictionaryObject):
            return False  # /OpenAction boleh berupa tujuan halaman (larik), bukan aksi
        jenis = _nilai(aksi.get("/S"))
        if jenis == "/Launch":
            return True
        if jenis == "/JavaScript":
            self.ada_javascript = True
        lanjutan = aksi.get("/Next")  # aksi atau daftar aksi
        isi_lanjutan = _nilai(lanjutan)
        antrean.extend(isi_lanjutan if isinstance(isi_lanjutan, ArrayObject) else [lanjutan])
        return False

    def _simpul_sisipan(self, obj: Any, antrean: list) -> bool:
        """Simpul pohon nama /EmbeddedFiles."""
        simpul = _nilai(obj)
        if not isinstance(simpul, DictionaryObject):
            return False
        anak = _nilai(simpul.get("/Kids"))
        if isinstance(anak, ArrayObject):
            antrean.extend(anak)
        pasangan = _nilai(simpul.get("/Names"))  # [nama, berkas, nama, berkas, ...]
        return isinstance(pasangan, ArrayObject) and any(
            self._coba(self._sisipan, berkas, nama) for nama, berkas in zip(pasangan[::2], pasangan[1::2])
        )

    def _sisipan(self, obj: Any, nama_pohon: Any = None) -> bool:
        berkas = _nilai(obj)
        kamus = berkas if isinstance(berkas, DictionaryObject) else DictionaryObject()
        kandidat = [_nilai(kamus.get(k)) for k in ("/UF", "/F", "/DOS", "/Mac", "/Unix")]
        kandidat = [n for n in kandidat if isinstance(n, (str, bytes)) and n]
        if not kandidat:
            kandidat = [n for n in (_nilai(nama_pohon), berkas) if isinstance(n, (str, bytes))]
        # Windows mengabaikan titik/spasi di akhir nama ("setup.exe. " tetap program).
        nama = [(n.decode("latin-1") if isinstance(n, bytes) else n).rstrip(". \x00").lower() for n in kandidat]
        if any(n.endswith(EKSTENSI_PROGRAM) for n in nama):
            return True

        dokumen_zip = bool(nama) and all(n.endswith(EKSTENSI_DOKUMEN_ZIP) for n in nama)
        isi = _nilai(kamus.get("/EF"))
        return isinstance(isi, DictionaryObject) and any(
            self._coba(self._isi_program, aliran_pdf, dokumen_zip) for aliran_pdf in isi.values()
        )

    @staticmethod
    def _isi_program(obj: Any, dokumen_zip: bool) -> bool:
        aliran_pdf = _nilai(obj)
        if not isinstance(aliran_pdf, StreamObject):
            return False
        awal = _awal_isi_sisipan(aliran_pdf)
        return awal.startswith(TANDA_BUKAN_PDF) and not (dokumen_zip and awal.startswith(TANDA_ZIP))


def _pdf_tidak_aman(reader: PdfReader, ukuran: int) -> bool:
    """True bila PDF memuat aksi /Launch atau sisipan program. Tidak pernah melempar galat."""
    pemeriksa = _PemeriksaKeamananPdf()
    berbahaya = pemeriksa._coba(pemeriksa.berbahaya, reader)
    if pemeriksa.galat:
        logger.info(
            "Pemeriksaan aksi PDF tidak lengkap: %d objek dilewati, galat pertama %s (%d byte)",
            len(pemeriksa.galat), pemeriksa.galat[0], ukuran,
        )
    if pemeriksa.ada_javascript:
        logger.info("PDF memuat JavaScript; tidak dijalankan (%d byte)", ukuran)
    return berbahaya


def validate_pdf(filename: str, content: bytes, max_bytes: int) -> PdfInfo:
    """
    Validasi berkas PDF sesuai aturan tetap:
    1. Ekstensi case-insensitive harus .pdf
    2. len(content) == 0 -> berkas_kosong
    3. len(content) > max_bytes -> ukuran_melebihi_batas
    4. Diawali tanda program/arsip (TANDA_BUKAN_PDF) -> format_tidak_didukung
    5. b'%PDF-' harus muncul dalam 1024 byte pertama -> format_tidak_didukung
    6. Buka dengan PdfReader:
       - enkripsi dengan user password -> pdf_terenkripsi
       - enkripsi dengan owner password (tanpa user pass) -> diterima, terproteksi=True
       - gagal buka -> pdf_rusak
       - tanpa halaman -> pdf_rusak
       - aksi /Launch atau sisipan berkas program -> pdf_tidak_aman
    Mengembalikan PdfInfo(terproteksi, jumlah_halaman).
    """
    ext = Path(filename).suffix if filename else ""
    if not ext or ext.lower().lstrip(".") not in FORMAT_UNGGAH_DITERIMA:
        raise FileValidationError(
            code=FileRejectCode.format_tidak_didukung,
            message=f"Hanya berkas PDF yang diterima. Berkas '{filename}' berekstensi '{ext}'.",
        )

    size = len(content)
    if size == 0:
        raise FileValidationError(
            code=FileRejectCode.berkas_kosong,
            message=f"Berkas PDF '{filename}' kosong (0 byte).",
        )

    if size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise FileValidationError(
            code=FileRejectCode.ukuran_melebihi_batas,
            message=f"Ukuran berkas ({size} byte) melebihi batas maksimal {limit_mb} MB.",
        )

    if content.startswith(TANDA_BUKAN_PDF):
        raise FileValidationError(code=FileRejectCode.format_tidak_didukung, message=PESAN_ISI_PROGRAM)

    header = content[:1024]
    if b"%PDF-" not in header:
        raise FileValidationError(
            code=FileRejectCode.format_tidak_didukung,
            message="Isi berkas bukan PDF yang valid meskipun berekstensi .pdf.",
        )

    # 6. Buka dengan PdfReader untuk memeriksa keutuhan PDF, proteksi kata sandi, dan aksi berbahaya
    aliran = io.BytesIO(content)
    reader = None
    try:
        reader = PdfReader(aliran, strict=False)
        terproteksi = False
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                raise FileValidationError(
                    code=FileRejectCode.pdf_terenkripsi,
                    message="PDF terenkripsi (butuh kata sandi untuk dibuka).",
                )
            terproteksi = True
        pages_count = len(reader.pages)
        if pages_count == 0:
            raise FileValidationError(
                code=FileRejectCode.pdf_rusak,
                message="PDF tidak memiliki halaman",
            )
        if _pdf_tidak_aman(reader, size):
            raise FileValidationError(code=FileRejectCode.pdf_tidak_aman, message=PESAN_PDF_TIDAK_AMAN)
        return PdfInfo(terproteksi=terproteksi, jumlah_halaman=pages_count)
    except FileValidationError:
        raise
    except Exception as exc:
        # Pesan galat pypdf bisa memuat potongan isi berkas: cukup jenis galat dan ukurannya.
        logger.info("PDF rusak atau tidak bisa dibuka: %s (%d byte)", type(exc).__name__, size)
        raise FileValidationError(
            code=FileRejectCode.pdf_rusak,
            message="Berkas PDF rusak atau tidak lengkap sehingga tidak bisa dibuka. Unduh ulang atau minta berkas aslinya.",
        )
    finally:
        lepas_pembaca_pdf(reader, aliran)


def sha256_berkas(path: Path, ukuran_blok: int = 1024 * 1024) -> str:
    """SHA-256 berkas di disk, dibaca per blok (nilai sama dengan hash seluruh isi, tanpa memuatnya utuh)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while blok := f.read(ukuran_blok):
            h.update(blok)
    return h.hexdigest()


def fingerprint(content: bytes) -> FileFingerprint:
    """Hitung hash SHA-256 dan ukuran byte dari isi berkas."""
    sha256 = hashlib.sha256(content).hexdigest()
    return FileFingerprint(sha256=sha256, size_bytes=len(content))
