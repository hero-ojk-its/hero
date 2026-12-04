"""
app/services/bidang_baku.py
Satukan nilai `bidang` ke KODE kategori baku (issue #275, audit Data/ML 3 Des 2026 §3.3).

Sumber aturan: `pipeline/config/kategori.yaml` (ADR-07, satu sumber aturan) dan
`pipeline/hero/kb/classify.py::normalise_bidang`. Image backend hanya berisi `backend/`, jadi
backend TIDAK boleh mengimpor paket `pipeline`: tabel di bawah adalah SALINAN yang dijaga
tes sinkron (`tests/test_bidang_baku.py`). Ubah kategori di `kategori.yaml` dulu, lalu salin ke sini.

Kode dipakai, bukan label: kode stabil, label boleh berubah tanpa memindahkan data.
`lain-lain` (kategori_default pipeline) sengaja tidak ada: backend menulis `None` bila tidak ada
sektor yang terdeteksi.
"""
import re
from typing import Dict, List, Optional, Tuple

# (kode, label, sektor_jdih) — urutan sama dengan `kategori:` di pipeline/config/kategori.yaml (versi 3).
KATEGORI_BIDANG: List[Tuple[str, str, Tuple[str, ...]]] = [
    ("perbankan", "Perbankan", ("Perbankan",)),
    ("pasar-modal", "Pasar Modal, Derivatif & Bursa Karbon",
     ("Pasar Modal, Keuangan Derivatif, dan Bursa Karbon",)),
    ("iknb", "Industri Keuangan Non-Bank", (
        "IKNB (Sebelum UU Nomor 4 Tahun 2023)",
        "Perasuransian, Penjaminan, dan Dana Pensiun",
        "Lembaga Pembiayaan,Perusahaan Modal Ventura,Lembaga Keuangan Mikro,dan Lembaga Jasa Keuangan Lainnya",
    )),
    ("perlindungan-konsumen", "Perilaku Usaha & Pelindungan Konsumen",
     ("Perilaku Pelaku Usaha Jasa Keuangan, Edukasi dan Pelindungan Konsumen",)),
    ("teknologi-informasi", "Teknologi Informasi & Inovasi Keuangan Digital",
     ("Inovasi Teknologi Sektor Keuangan, Aset Keuangan Digital dan Aset Kripto",)),
    ("apu-ppt", "APU-PPT", ()),
    ("tata-kelola", "Tata Kelola & Manajemen Risiko", ()),
    ("kelembagaan", "Kelembagaan OJK", ()),
]

# Salinan PERSIS `_ALIAS_BIDANG` di pipeline/hero/kb/classify.py (disalin 4 Des 2026, sesudah PR #273).
# Dijaga tes sinkron. Kunci TANPA tanda baca (lihat `_tanpa_tanda`).
ALIAS_BIDANG: Dict[str, str] = {
    "asuransi": "iknb",
    "perasuransian": "iknb",
    "dana pensiun": "iknb",
    "fintech": "iknb",                 # pinjol/LPBBTI diawasi IKNB (lihat `kecuali` di kategori.yaml)
    "pasar modal": "pasar-modal",
    "tata kelola it ai": "teknologi-informasi",
    "tata kelola it dan ai": "teknologi-informasi",
    "teknologi informasi": "teknologi-informasi",
    "apu ppt": "apu-ppt",
    "ppdp": "iknb",                    # Perasuransian, Penjaminan, Dana Pensiun (singkatan JDIH)
    "pvml": "iknb",                    # Pembiayaan, Ventura, LKM, Lainnya
    "epk": "perlindungan-konsumen",    # Edukasi & Pelindungan Konsumen
}

KODE_BIDANG: Tuple[str, ...] = tuple(kode for kode, _, _ in KATEGORI_BIDANG)


def sektor_key(label: str) -> str:
    """Sama dengan `classify.sektor_key`: JDIH mengeja sektor yang sama tidak konsisten ("Penjaminan , dan")."""
    return re.sub(r"\s+", " ", re.sub(r"\s*,\s*", ", ", label.strip().lower()))


def _tanpa_tanda(kunci: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", kunci)).strip()


_PETA_PERSIS: Tuple[Dict[str, str], ...] = (
    {kode.lower(): kode for kode, _, _ in KATEGORI_BIDANG},
    {sektor_key(label): kode for kode, label, _ in KATEGORI_BIDANG},
    {sektor_key(s): kode for kode, _, sektor in KATEGORI_BIDANG for s in sektor},
)
_PETA_POLOS: Tuple[Dict[str, str], ...] = tuple(
    {_tanpa_tanda(k): v for k, v in peta.items()} for peta in _PETA_PERSIS
) + (ALIAS_BIDANG,)


def normalisasi_bidang(nilai: Optional[str]) -> Optional[str]:
    """Satukan nilai `bidang` ke kode kategori (`iknb`, `pasar-modal`, …); semantik = `normalise_bidang` pipeline.

    Dikenali (berurutan): kode, label kategori, label sektor JDIH (termasuk ejaan spasi/koma yang tak
    konsisten), versi tanpa tanda baca dari ketiganya, lalu alias. "A; B" → segmen pertama (sektor
    pengawas). `None`/kosong → `None`. Nilai yang tidak dikenali dikembalikan apa adanya (spasi
    dirapikan): menghapusnya menghilangkan satu-satunya petunjuk kategori. Idempoten.
    """
    if nilai is None:
        return None
    teks = " ".join(str(nilai).split())
    if not teks:
        return None
    kunci = sektor_key(teks)
    for peta in _PETA_PERSIS:
        if kunci in peta:
            return peta[kunci]
    polos = _tanpa_tanda(kunci)
    for peta in _PETA_POLOS:
        if polos in peta:
            return peta[polos]
    if ";" in teks:
        pertama = teks.split(";", 1)[0]
        utama = normalisasi_bidang(pertama)
        if utama and utama != pertama.strip():
            return utama
    return teks


def label_bidang(kode: Optional[str]) -> Optional[str]:
    """Label tampilan untuk sebuah kode (None bila bukan kode baku). Tidak dipakai mengubah respons API."""
    return next((label for k, label, _ in KATEGORI_BIDANG if k == kode), None)
