"""
app/schemas/user.py
Skema Pydantic untuk manajemen pengguna dan profil peran (Langkah 23, US-01 #32).
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator

from app.core.permissions import Izin, PeranPengguna


def _rapikan_teks(nilai: Any) -> Any:
    """Membuang spasi di awal/akhir; teks yang kosong setelahnya menjadi None."""
    if isinstance(nilai, str):
        return nilai.strip() or None
    return nilai


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    nama_lengkap: Optional[str] = None
    unit_kerja: Optional[str] = None
    role: str
    is_active: bool
    created_at: Optional[datetime] = None
    izin_khusus: Optional[List[str]] = Field(None, description="Izin khusus akun (urut abjad); null = ikut bawaan peran")
    izin_efektif: List[str] = Field(..., description="Izin yang berlaku saat ini (urut abjad); kosong bila akun nonaktif")


class IzinKatalogItem(BaseModel):
    kode: str
    label: str
    kelompok: str
    keterangan: str
    butuh: List[str] = Field(..., description="Kode izin lain yang wajib ikut dicentang")


class KatalogIzinResponse(BaseModel):
    izin: List[IzinKatalogItem]
    bawaan_peran: Dict[str, List[str]] = Field(..., description="Kode izin bawaan tiap peran (urut abjad)")


class UserCreateIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=100, description="Username unik login")
    password: str = Field(..., min_length=12, description="Password minimal 12 karakter")
    role: PeranPengguna = Field(..., description="Peran akses pengguna")
    nama_lengkap: Optional[str] = Field(None, max_length=150, description="Nama lengkap pengguna")
    unit_kerja: Optional[str] = Field(None, max_length=150, description="Unit kerja / divisi")
    izin_khusus: Optional[List[Izin]] = Field(None, description="Daftar kode izin khusus akun; null = ikut bawaan peran, [] = tanpa izin")

    _rapikan = field_validator("nama_lengkap", "unit_kerja", mode="before")(_rapikan_teks)


class UserUpdateIn(BaseModel):
    role: Optional[PeranPengguna] = Field(None, description="Peran akses baru")
    is_active: Optional[bool] = Field(None, description="Status aktif pengguna")
    nama_lengkap: Optional[str] = Field(None, max_length=150, description="Nama lengkap pengguna; null atau teks kosong = dikosongkan")
    unit_kerja: Optional[str] = Field(None, max_length=150, description="Unit kerja / divisi; null atau teks kosong = dikosongkan")
    password: Optional[str] = Field(None, min_length=12, description="Password baru minimal 12 karakter")
    izin_khusus: Optional[List[Izin]] = Field(
        None,
        description="Daftar kode izin khusus akun; null = ikut bawaan peran, [] = tanpa izin. Bila field tidak dikirim, izin khusus tidak berubah, kecuali peran diganti (kembali ke null)",
    )

    _rapikan = field_validator("nama_lengkap", "unit_kerja", mode="before")(_rapikan_teks)
