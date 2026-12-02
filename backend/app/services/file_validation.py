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
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pypdf import PdfReader

logger = logging.getLogger("hero")

# Format (ekstensi tanpa titik, huruf kecil) yang diterima validate_pdf; dibuka ke frontend lewat
# GET /api/v1/konfigurasi (`unggah.format_diterima`).
FORMAT_UNGGAH_DITERIMA: tuple[str, ...] = ("pdf",)


class FileRejectCode(str, enum.Enum):
    format_tidak_didukung = "format_tidak_didukung"  # ekstensi bukan .pdf ATAU header bukan %PDF-
    berkas_kosong = "berkas_kosong"
    ukuran_melebihi_batas = "ukuran_melebihi_batas"
    pdf_rusak = "pdf_rusak"
    pdf_terenkripsi = "pdf_terenkripsi"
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


def validate_pdf(filename: str, content: bytes, max_bytes: int) -> PdfInfo:
    """
    Validasi berkas PDF sesuai aturan tetap:
    1. Ekstensi case-insensitive harus .pdf
    2. len(content) == 0 -> berkas_kosong
    3. len(content) > max_bytes -> ukuran_melebihi_batas
    4. b'%PDF-' harus muncul dalam 1024 byte pertama -> format_tidak_didukung
    5. Buka dengan PdfReader:
       - enkripsi dengan user password -> pdf_terenkripsi
       - enkripsi dengan owner password (tanpa user pass) -> diterima, terproteksi=True
       - gagal buka -> pdf_rusak
       - tanpa halaman -> pdf_rusak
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

    header = content[:1024]
    if b"%PDF-" not in header:
        raise FileValidationError(
            code=FileRejectCode.format_tidak_didukung,
            message="Isi berkas bukan PDF yang valid meskipun berekstensi .pdf.",
        )

    # 5. Buka dengan PdfReader untuk memeriksa keutuhan PDF dan proteksi kata sandi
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
