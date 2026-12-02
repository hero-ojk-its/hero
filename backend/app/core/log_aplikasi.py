"""
app/core/log_aplikasi.py
Konfigurasi log aplikasi (logger `hero` dan turunannya) di satu tempat, dipanggil sekali dari app/main.py.

Uvicorn hanya memasang handler untuk logger miliknya. Tanpa konfigurasi ini level efektif `hero` adalah WARNING
(warisan root) dan semua `logger.info` aplikasi tidak pernah tercetak.
Root logger serta logger uvicorn, sqlalchemy, dan httpx tidak disentuh.
"""
import logging
import sys
from typing import Optional

from app.config import settings

FORMAT_LOG = "%(asctime)s %(levelname)s %(name)s %(message)s"
TINGKAT_LOG = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

logger = logging.getLogger("hero")


class HandlerStderr(logging.StreamHandler):
    """Menulis ke `sys.stderr` yang berlaku saat baris dicetak (bukan yang dipegang saat handler dibuat)."""

    def __init__(self) -> None:
        logging.Handler.__init__(self)

    @property
    def stream(self):
        return sys.stderr


def konfigurasi_log(tingkat: Optional[str] = None) -> None:
    """
    Atur level logger `hero` dari `tingkat` / setting `log_level` (env LOG_LEVEL) dan pasang SATU handler stderr bila
    `hero` belum punya handler. Idempoten. Nilai yang tidak sah tidak mematikan server: dipakai INFO + peringatan.
    """
    diminta = (tingkat if tingkat is not None else settings.log_level).strip().upper()
    logger.setLevel(diminta if diminta in TINGKAT_LOG else "INFO")
    if not logger.handlers:
        handler = HandlerStderr()
        handler.setFormatter(logging.Formatter(FORMAT_LOG))
        logger.addHandler(handler)
    if diminta not in TINGKAT_LOG:
        logger.warning("LOG_LEVEL tidak sah; memakai INFO. Nilai yang sah: %s.", ", ".join(TINGKAT_LOG))
