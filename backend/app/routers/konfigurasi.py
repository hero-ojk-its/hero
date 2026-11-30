"""
app/routers/konfigurasi.py
Konfigurasi publik aplikasi untuk frontend (batas unggah, status login, versi).

Endpoint ini sengaja TANPA autentikasi (juga saat AUTH_ENABLED=true) karena frontend membutuhkannya
sebelum login. Isinya hanya nilai yang aman dibuka; jangan menambahkan URL internal, path, kunci,
atau nama basis data ke respons ini.
"""
from fastapi import APIRouter

from app.config import settings
from app.schemas.konfigurasi import KonfigurasiResponse, KonfigurasiUnggah
from app.services.file_validation import FORMAT_UNGGAH_DITERIMA

router = APIRouter()


@router.get(
    "",
    response_model=KonfigurasiResponse,
    summary="Konfigurasi Publik Aplikasi",
    description=(
        "Batas unggah, status login, dan versi backend untuk frontend. Publik tanpa token (juga saat "
        "AUTH_ENABLED=true); dipanggil sekali per sesi. Nilai dibaca dari konfigurasi yang sama dengan "
        "validasi unggah sebenarnya."
    ),
)
def get_konfigurasi() -> KonfigurasiResponse:
    return KonfigurasiResponse(
        unggah=KonfigurasiUnggah(
            max_upload_mb=settings.max_upload_mb,
            max_fetch_mb=settings.max_fetch_mb,
            format_diterima=list(FORMAT_UNGGAH_DITERIMA),
        ),
        auth_enabled=settings.auth_enabled,
        versi_api=settings.app_version,
    )
