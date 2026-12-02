"""
app/core/memori.py
Catatan pemakaian memori proses di log (awalan `[Memori]`) agar OOM bisa dilacak dari log server.

Hanya angka RSS dan nama kegiatan/ID yang dicatat: tanpa nama berkas, isi berkas, atau data pengguna.
Tanpa paket tambahan: RSS dibaca dari /proc/self/statm dan puncaknya dari resource.getrusage (Linux).
Di platform lain pencatatan dilewati diam-diam.
"""
import logging
import os
from typing import Optional, Tuple

logger = logging.getLogger("hero.memori")

_MB = 1024 * 1024


def _siapkan_logger() -> None:
    """
    Uvicorn tidak memasang handler pada root, sehingga level efektif logger "hero" adalah WARNING dan INFO tidak
    pernah keluar. Logger ini diberi level INFO sendiri, dan handler stderr HANYA bila belum ada handler lain di
    atasnya (agar tidak dobel bila logging aplikasi kelak dikonfigurasi). Level logger lain tidak diubah.
    """
    logger.setLevel(logging.INFO)
    if not logger.hasHandlers():
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)


def baca_rss_mb() -> Optional[Tuple[float, float]]:
    """(RSS sekarang, RSS puncak sejak proses dimulai) dalam MB; None bila platform tidak mendukung."""
    try:
        import resource  # hanya ada di Unix

        with open("/proc/self/statm", encoding="ascii") as f:
            halaman_residen = int(f.read().split()[1])
        rss = halaman_residen * os.sysconf("SC_PAGE_SIZE") / _MB
        puncak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # Linux: KB
        return rss, max(rss, puncak)
    except Exception:
        return None


def catat_memori(kegiatan: str) -> None:
    """Satu baris `[Memori] <kegiatan> selesai: rss=… MB puncak=… MB`. Tidak pernah melempar galat."""
    try:
        angka = baca_rss_mb()
        if angka is None:
            return
        _siapkan_logger()
        logger.info("[Memori] %s selesai: rss=%.0f MB puncak=%.0f MB", kegiatan, angka[0], angka[1])
    except Exception:
        pass
