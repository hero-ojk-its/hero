"""
app/services/isi_regulasi_service.py
Pemeriksaan ISI berkas unggahan: menolak PDF yang jelas bukan dokumen peraturan (UAT DPEA 1.4 & 2.1).

Heuristik atas teks sampel (5 halaman awal + halaman terakhir), sengaja konservatif: lebih baik meloloskan regulasi
yang aneh daripada menolak regulasi asli.
1. Teks tidak terbaca (kurang dari MIN_KATA_TERBACA kata, atau teks panjang yang hampir tanpa kata umum = huruf font
   rusak) -> tidak bisa dinilai: DITERIMA dengan peringatan `teks_tidak_terbaca`.
2. Lolos bila memenuhi SATU dari:
   A. frasa jenis (PERATURAN, SURAT EDARAN, KEPUTUSAN, UNDANG-UNDANG, ...) ATAU nomor regulasi,
      DAN penanda struktur (Pasal N, BAB romawi, Menimbang, Mengingat, Memutuskan, butir romawi "I. ...");
   B. jenis regulasi yang spesifik (REGULATION_TYPE_PATTERNS) DAN nomor regulasi — untuk abstrak/FAQ/lampiran resmi
      yang tidak memuat Pasal;
   C. Catatan Dinas / Nota Dinas (dokumen internal DPEA, tanpa Pasal): frasa "CATATAN DINAS"/"NOTA DINAS" ATAU nomor
      CD-250/MS.141/2024 / ND-…, DAN penanda kop (Yth, Dari, Hal, Perihal, Sifat, Lampiran).
3. Selain itu -> `bukan_dokumen_regulasi`.
Dikalibrasi baca-saja pada PDF regulasi OJK/BI/UU asli di storage dev lokal (0 tertolak).
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from app.services.metadata_extraction_service import (
    RE_BARE_SLASH,
    RE_NUMBER_SLASH,
    RE_NUMBER_TAHUN,
    REGULATION_TYPE_PATTERNS,
    _extract_pdf_text_sample,
)

KODE_BUKAN_REGULASI = "bukan_dokumen_regulasi"
KODE_TEKS_TIDAK_TERBACA = "teks_tidak_terbaca"

PESAN_BUKAN_REGULASI = (
    "Berkas tidak terlihat seperti dokumen peraturan (tidak ditemukan penanda seperti 'PERATURAN …', nomor regulasi, "
    "atau 'Pasal'). Pastikan yang diunggah adalah dokumen peraturan resmi, rancangan peraturan, atau Catatan/Nota Dinas "
    "dalam format PDF."
)
PESAN_TEKS_TIDAK_TERBACA = (
    "Teks berkas tidak terbaca (kemungkinan hasil pindaian). Metadata dan analisa mungkin tidak lengkap."
)

MIN_KATA_TERBACA = 20  # pindaian asli: 0 kata; regulasi asli berteks: >= 206 kata
MIN_KATA_CEK_FONT = 200  # teks panjang tanpa kata umum = pemetaan font rusak, bukan bahasa apa pun
MIN_RASIO_KATA_UMUM = 0.01  # regulasi asli: >= 0,07
_KATA_UMUM = frozenset(
    "dan yang di ke dari untuk dengan dalam pada atau ini itu adalah oleh sebagai the and of to in for is on".split()
)

# Frasa jenis dan struktur dicari pada teks TANPA spasi: ekstraksi PDF sering memecah kata ("P E R A T U R A N").
_RE_FRASA_JENIS = re.compile(
    r"PERATURAN|SURATEDARAN|KEPUTUSAN|UNDANG-?UNDANG|INSTRUKSIPRESIDEN|MAKLUMAT|KETETAPANMAJELIS", re.IGNORECASE
)
_STRUKTUR_RAPAT = (
    ("Pasal", re.compile(r"PASAL\d", re.IGNORECASE)),
    ("BAB", re.compile(r"BAB[IVXLC]+", re.IGNORECASE)),
    ("Menimbang", re.compile(r"MENIMBANG", re.IGNORECASE)),
    ("Mengingat", re.compile(r"MENGINGAT", re.IGNORECASE)),
    ("Memutuskan", re.compile(r"MEMUTUSKAN", re.IGNORECASE)),
)
_RE_BUTIR_ROMAWI = re.compile(r"(?m)^\s*[IVX]{1,5}\.\s+[A-Z]")
_RE_FRASA_DINAS = re.compile(r"(?:CATATAN|NOTA)DINAS", re.IGNORECASE)  # pada teks tanpa spasi
_RE_NOMOR_DINAS = re.compile(r"(?:CD|ND)-\d+(?:/[A-Z0-9.]+)+/\d{4}", re.IGNORECASE)  # pada teks tanpa spasi
# Kata kop berlaku di awal baris atau diikuti titik/titik dua, agar "dari" di tengah kalimat tidak dihitung.
_RE_KOP_DINAS = re.compile(
    r"^[ \t]*(?:yth|dari|hal|perihal|sifat|lampiran)\b|\b(?:yth|dari|hal|perihal|sifat|lampiran)\s*[.:]",
    re.IGNORECASE | re.MULTILINE,
)
_RE_KOP_DINAS_RAPAT = re.compile(r"YTH[.:]|(?:DARI|HAL|PERIHAL|SIFAT|LAMPIRAN):", re.IGNORECASE)
_RE_JENIS_KHUSUS = [(re.compile(pola, re.IGNORECASE), jenis) for pola, jenis in REGULATION_TYPE_PATTERNS]


@dataclass(frozen=True)
class HasilIsi:
    """kode: None = terlihat sebagai regulasi; selain itu KODE_BUKAN_REGULASI / KODE_TEKS_TIDAK_TERBACA."""
    kode: Optional[str]
    penanda: List[str] = field(default_factory=list)


def _teks_terbaca(teks: str) -> bool:
    kata = re.findall(r"[A-Za-z]{2,}", teks)
    if sum(1 for k in kata if len(k) >= 3) < MIN_KATA_TERBACA:
        return False
    if len(kata) < MIN_KATA_CEK_FONT:
        return True
    return sum(1 for k in kata if k.lower() in _KATA_UMUM) / len(kata) >= MIN_RASIO_KATA_UMUM


def nilai_isi_teks(teks: Optional[str]) -> HasilIsi:
    """Nilai teks sampel sebuah dokumen (lihat aturan di docstring modul)."""
    teks = teks or ""
    if not _teks_terbaca(teks):
        return HasilIsi(KODE_TEKS_TIDAK_TERBACA)

    rapat = re.sub(r"\s+", "", teks)
    frasa = _RE_FRASA_JENIS.search(rapat)
    khusus = next((jenis for pola, jenis in _RE_JENIS_KHUSUS if pola.search(teks)), None)
    nomor = any(r.search(teks) for r in (RE_BARE_SLASH, RE_NUMBER_TAHUN, RE_NUMBER_SLASH))
    struktur = [nama for nama, pola in _STRUKTUR_RAPAT if pola.search(rapat)]
    if _RE_BUTIR_ROMAWI.search(teks):
        struktur.append("butir romawi")

    dinas = _RE_FRASA_DINAS.search(rapat) or _RE_NOMOR_DINAS.search(rapat)
    if dinas and (_RE_KOP_DINAS.search(teks) or _RE_KOP_DINAS_RAPAT.search(rapat)):
        return HasilIsi(None, [dinas.group(0).upper(), "kop dinas"])

    penanda = [p for p in (khusus or (frasa and frasa.group(0).upper()), "nomor" if nomor else None) if p] + struktur
    if ((frasa or nomor) and struktur) or (khusus and nomor):
        return HasilIsi(None, penanda)
    return HasilIsi(KODE_BUKAN_REGULASI, penanda)


def nilai_isi_pdf(content: bytes) -> HasilIsi:
    """Nilai isi PDF. Teks yang gagal diekstrak dianggap tidak terbaca (tidak ditolak)."""
    return nilai_isi_teks(_extract_pdf_text_sample(content)[1])
