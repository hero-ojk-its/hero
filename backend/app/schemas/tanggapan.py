"""
app/schemas/tanggapan.py
Skema Pydantic untuk penandaan dan tanggapan temuan harmonisasi (Langkah 39, US-49 #71)
serta isian ekspor draft tanggapan PoV (#82, US-58).
"""
from datetime import date, datetime
import json
from typing import Any, Dict, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catatan_dinas import IsianKopNaskahDinas


class TanggapanTemuanIn(BaseModel):
    temuan: Dict[str, Any] = Field(..., description="Objek temuan dari respons harmonisasi")
    penilaian: str = Field(..., description="Penilaian analis: 'valid' atau 'tidak_relevan'")
    catatan: Optional[str] = Field(None, description="Catatan analis (maksimal 2000 karakter)")
    run_id: Optional[int] = Field(None, description="ID eksekusi tempat temuan ditandai")
    dinilai_oleh_nama: Optional[str] = Field(None, max_length=255, description="Nama penilai opsional (terutama mode auth mati)")

    @field_validator("temuan")
    @classmethod
    def validate_temuan(cls, v: Any) -> Dict[str, Any]:
        if not isinstance(v, dict):
            raise ValueError("Objek temuan harus berupa dictionary")
        jenis = v.get("jenis")
        if not isinstance(jenis, str) or not jenis.strip():
            raise ValueError("Objek temuan wajib memiliki field 'jenis' berupa teks tidak kosong")
        try:
            dumped = json.dumps(v)
        except Exception:
            raise ValueError("Objek temuan tidak dapat diserialisasi ke JSON")
        if len(dumped) > 20000:
            raise ValueError("Ukuran objek temuan melebihi batas maksimal (20.000 karakter)")
        return v

    @field_validator("penilaian")
    @classmethod
    def validate_penilaian(cls, v: str) -> str:
        if v not in ("valid", "tidak_relevan"):
            raise ValueError("Penilaian hanya boleh bernilai 'valid' atau 'tidak_relevan'")
        return v

    @field_validator("catatan")
    @classmethod
    def validate_catatan(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) > 2000:
            raise ValueError("Catatan maksimal 2000 karakter")
        return v

    @field_validator("dinilai_oleh_nama")
    @classmethod
    def validate_dinilai_oleh_nama(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) > 255:
            raise ValueError("Nama penilai maksimal 255 karakter")
        return v


class TanggapanTemuanResponse(BaseModel):
    id: int
    document_id: int
    kunci_temuan: str
    run_id: Optional[int] = None
    temuan_id_ml: Optional[str] = None
    penilaian: str
    catatan: Optional[str] = None
    ringkasan_temuan: Optional[Dict[str, Any]] = None
    dinilai_oleh: Optional[int] = None
    dinilai_oleh_nama: Optional[str] = None
    dibuat: datetime
    diperbarui: datetime

    model_config = ConfigDict(from_attributes=True)


class RekapJumlah(BaseModel):
    valid: int = 0
    tidak_relevan: int = 0
    total: int = 0


class RekapTanggapanResponse(BaseModel):
    total: RekapJumlah
    per_jenis: Dict[str, RekapJumlah]
    filter: Dict[str, Any]


class TanggapanPovEksporIn(IsianKopNaskahDinas):
    """
    Isian ekspor draft tanggapan PoV ke DOCX/PDF berkop Catatan Dinas.
    Aturan validasi kop (panjang maksimum, karakter kontrol, format, tanggal) sama dengan
    CatatanDinasExportIn karena diwarisi dari IsianKopNaskahDinas. Batas `sudah` diperiksa di gerbang
    (sama dengan POST /api/v1/ml/tanggapan/{document_id}).
    """

    format: Optional[str] = Field("docx", description="Format berkas: docx (bawaan) atau pdf")
    nomor_cd: Optional[str] = Field(None, description="Nomor Catatan Dinas (maks 60); kosong = placeholder")
    tanggal: Optional[date] = Field(None, description="Tanggal (YYYY-MM-DD); kosong = placeholder")
    yth: Optional[str] = Field(None, description="Yth. (maks 200); kosong = `surat.kepada` dari layanan analisa")
    dari: Optional[str] = Field(None, description="Dari (maks 200); kosong = `surat.dari` dari layanan analisa")
    sifat: Optional[str] = Field(None, description="Sifat (maks 60); kosong = bawaan Catatan Dinas")
    lampiran: Optional[str] = Field(None, description="Lampiran (maks 120); kosong = bawaan Catatan Dinas")
    hal: Optional[str] = Field(None, description="Hal (maks 300), dipakai apa adanya; kosong = `surat.hal` dengan judul dirapikan")
    penandatangan_jabatan: Optional[str] = Field(None, description="Jabatan penandatangan (maks 200)")
    penandatangan_nama: Optional[str] = Field(None, description="Nama penandatangan (maks 200)")
    penandatangan_nip: Optional[str] = Field(None, description="NIP penandatangan (maks 30)")
    sudah: Optional[Dict[str, str]] = Field(
        None,
        description='Tanggapan yang sudah ditulis analis per pasal, mis. {"Pasal 5": "..."} '
        "(maks 300 pasal, kunci maks 40 karakter, teks maks 4000 karakter). Diteruskan ke layanan analisa.",
    )
