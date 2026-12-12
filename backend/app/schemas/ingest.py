"""
app/schemas/ingest.py
Pydantic schemas untuk endpoint ingest PDF, status pipeline, jobs, dan penanganan kegagalan (retry queue).
"""
from datetime import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field, field_validator


class PeringatanIsiResponse(BaseModel):
    """Peringatan untuk berkas yang tetap diterima."""
    kode: str = Field(..., description="Kode peringatan, mis. teks_tidak_terbaca")
    pesan: str = Field(..., description="Kalimat untuk pengguna")


class IngestItemDetailResponse(BaseModel):
    filename: str
    status: str = Field(..., description="Status hasil: success | duplicate | failed")
    document_id: Optional[int] = None
    duplicate_of_document_id: Optional[int] = None
    failure_id: Optional[int] = None
    title: Optional[str] = None
    regulation_number: Optional[str] = None
    file_size_bytes: Optional[int] = None
    file_hash: Optional[str] = None
    message: Optional[str] = None
    error: Optional[str] = None
    reason_code: Optional[str] = None
    label_alasan: Optional[str] = None
    placement: Optional[Dict[str, Any]] = None
    peringatan: Optional[PeringatanIsiResponse] = Field(
        None, description="Peringatan isi untuk berkas yang diterima (status tetap success); null = tidak ada"
    )
    duplikat_peran: Optional[str] = Field(
        None,
        description="Khusus status duplicate: peran dokumen yang sudah ada (draft_kajian | corpus_eksisting); null untuk status lain",
    )
    duplikat_aktif: Optional[bool] = Field(
        None,
        description="Khusus status duplicate: apakah dokumen yang sudah ada aktif (sesudah aktivasi otomatis bila terjadi)",
    )
    diaktifkan_kembali: Optional[bool] = Field(
        None,
        description="Khusus status duplicate: true bila draf nonaktif diaktifkan kembali otomatis oleh unggahan ini",
    )


class IngestUploadResponse(BaseModel):
    message: str
    job_id: int
    job_status: str
    total_files: int
    success_count: int
    duplicate_count: int
    duplikat_identitas_count: int = 0
    failed_count: int
    details: List[IngestItemDetailResponse]


class IngestStatusResponse(BaseModel):
    total_documents: int
    berlaku_documents: int
    dicabut_documents: int
    total_draft_kajian: int
    total_jobs: int
    open_failures: int = 0
    storage_path: str


class DuplicateCheckResponse(BaseModel):
    is_duplicate: bool
    message: str
    existing_document_id: Optional[int] = None
    regulation_number: Optional[str] = None


class ExtractedMetadataResponse(BaseModel):
    title: Optional[str] = None
    regulation_number: Optional[str] = None
    regulation_type: Optional[str] = None
    regulation_year: Optional[int] = None
    bidang: Optional[str] = None
    release_date: Optional[str] = None
    page_count: int = 0
    raw_preview: Optional[str] = None
    peringatan_isi: Optional[str] = Field(
        None,
        description="bukan_dokumen_regulasi | teks_tidak_terbaca; null = tidak ada peringatan atau VALIDASI_ISI_REGULASI nonaktif",
    )


class JobDocumentSummary(BaseModel):
    id: int
    title: str
    regulation_number: Optional[str] = None
    file_path_pdf: str
    access_classification: Optional[str] = None
    document_role: Optional[str] = None


class DuplicateDocumentInfo(BaseModel):
    id: int
    title: str
    regulation_number: Optional[str] = None
    is_active: bool = True
    access_classification: Optional[str] = None
    document_role: Optional[str] = None


LABEL_ALASAN_MAP = {
    "pdf_rusak": "PDF rusak",
    "pdf_terenkripsi": "PDF terkunci kata sandi",
    "pdf_tidak_aman": "PDF tidak aman",
    "format_tidak_didukung": "Format tidak didukung",
    "ukuran_melebihi_batas": "Ukuran melebihi batas",
    "berkas_kosong": "Berkas kosong",
    "bukan_dokumen_regulasi": "Bukan dokumen peraturan",
    "teks_kosong": "Teks tidak terbaca",
    "teks_kosong_ocr": "Teks tidak terbaca",
    "duplikat": "Duplikat",
    "percobaan_ekstraksi_habis": "Percobaan ekstraksi habis",
}


def format_label_alasan(reason_code: Optional[str]) -> Optional[str]:
    """Mengembalikan label bahasa Indonesia ramah pengguna untuk kode alasan kegagalan (Langkah 38)."""
    if not reason_code:
        return None
    return LABEL_ALASAN_MAP.get(reason_code, reason_code)


class JobFailureSummary(BaseModel):
    id: int
    original_filename: str
    failure_type: str
    reason_code: str
    label_alasan: Optional[str] = None
    message: str
    is_retryable: bool
    quarantine_path: Optional[str] = None
    attempt_count: int
    follow_up_status: str
    duplicate_of_document_id: Optional[int] = None
    duplicate_of_document: Optional[DuplicateDocumentInfo] = None


class JobSourceInfo(BaseModel):
    id: int
    name: str
    source_type: str


class JobDetailResponse(BaseModel):
    id: int
    job_type: str
    source_ref: Optional[str] = None
    source_id: Optional[int] = None
    source: Optional[JobSourceInfo] = None
    retry_of_failure_id: Optional[int] = None
    triggered_by: Optional[str] = None
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    success_count: int
    duplicate_count: int
    duplikat_identitas_count: int = 0
    failed_count: int
    total_found: Optional[int] = None
    processed_count: int = 0
    skipped_count: int = 0
    progress_percent: Optional[float] = None
    documents: List[JobDocumentSummary] = []
    failures: List[JobFailureSummary] = []


class JobListItemResponse(BaseModel):
    id: int
    job_type: str
    source_ref: Optional[str] = None
    source_id: Optional[int] = None
    source: Optional[JobSourceInfo] = None
    triggered_by: Optional[str] = None
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    success_count: int
    duplicate_count: int
    duplikat_identitas_count: int = 0
    failed_count: int
    total_found: Optional[int] = None
    processed_count: int = 0
    skipped_count: int = 0
    open_failures_count: int = 0


class FailureResponse(BaseModel):
    id: int
    job_id: int
    original_filename: str
    source_url: Optional[str] = None
    failure_type: str
    reason_code: str
    label_alasan: Optional[str] = None
    message: str
    is_retryable: bool
    quarantine_path: Optional[str] = None
    file_hash: Optional[str] = None
    file_size_bytes: Optional[int] = None
    duplicate_of_document_id: Optional[int] = None
    duplicate_of_document: Optional[DuplicateDocumentInfo] = None
    ingest_options: Dict[str, Any] = {}
    follow_up_status: str
    attempt_count: int
    last_retry_at: Optional[datetime] = None
    last_retry_job_id: Optional[int] = None
    resolved_document_id: Optional[int] = None
    handled_by_user_id: Optional[int] = None
    handling_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class FailureListResponse(BaseModel):
    total: int
    items: List[FailureResponse]


class FailureStatusUpdateRequest(BaseModel):
    follow_up_status: str
    handling_note: Optional[str] = None

    @field_validator("follow_up_status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        allowed = {"diabaikan", "belum_ditangani"}
        if v not in allowed:
            raise ValueError("Status hanya boleh 'diabaikan' atau 'belum_ditangani'.")
        return v


class FailureRetryRequest(BaseModel):
    category_id: Optional[int] = None
    access_classification: Optional[str] = None
    document_role: Optional[str] = None


class FailureBatchRetryRequest(BaseModel):
    failure_ids: List[int] = Field(..., min_length=1, max_length=50)


class FailureRetryResponse(BaseModel):
    failure: FailureResponse
    outcome: str
    document_id: Optional[int] = None
    job_id: int
    message: str


class BatchRetryResponse(BaseModel):
    results: List[FailureRetryResponse]
    success_count: int
    duplicate_count: int
    duplikat_identitas_count: int = 0
    failed_count: int
    skipped_count: int
