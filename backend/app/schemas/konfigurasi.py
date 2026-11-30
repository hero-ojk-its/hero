"""
app/schemas/konfigurasi.py
Skema respons konfigurasi publik aplikasi (GET /api/v1/konfigurasi) untuk frontend.
Hanya nilai yang aman dibuka tanpa login: tanpa URL internal, path, kunci, atau nama basis data.
"""
from typing import List

from pydantic import BaseModel, Field


class KonfigurasiUnggah(BaseModel):
    max_upload_mb: int = Field(..., description="Batas ukuran per berkas unggah manual (MB), sama dengan validasi unggah")
    max_fetch_mb: int = Field(..., description="Batas ukuran per berkas tarikan pindai/sumber (MB)")
    format_diterima: List[str] = Field(
        ..., description="Ekstensi berkas (tanpa titik, huruf kecil) yang diterima unggah manual, mis. [\"pdf\"]"
    )


class KonfigurasiResponse(BaseModel):
    unggah: KonfigurasiUnggah
    auth_enabled: bool = Field(..., description="true = login wajib (JWT Bearer); false = endpoint terbuka tanpa login")
    versi_api: str = Field(..., description="Versi backend HERO")
