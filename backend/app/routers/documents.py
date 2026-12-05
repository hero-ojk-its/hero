"""
Router: /api/v1/documents
Endpoint untuk membaca daftar dokumen regulasi, detail pasal-pasal,
unduhan PDF, pembacaan teks, koreksi metadata, serta antrean koreksi (needs-review).
"""
from datetime import date, datetime, timezone
import logging
import re
from typing import Optional, List, Dict, Any, Literal
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status, File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, and_, desc
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.document import Document
from app.models.category import Category
from app.models.article import Article, LegalReference
from app.models.enums import (
    KlasifikasiAkses,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
    JenisRujukan,
)
from app.schemas.article import (
    UpdateDocumentStatusIn,
    UpdateDocumentStatusResponse,
    UpdateDocumentActiveIn,
    UpdateDocumentActiveResponse,
)
from app.schemas.document import DocumentMetadataPatchResponse
from app.schemas.ingest import ExtractedMetadataResponse
from app.services.metadata_extraction_service import (
    process_extract_metadata_upload,
)
from app.core.memori import catat_memori
from app.core.permissions import (
    perlu_izin,
    perlu_salah_satu_izin,
    Izin,
    check_non_public_access,
    punya_izin,
)
from app.routers.auth import get_current_user
from app.services.audit_service import (
    record_audit,
    UPDATE_DOCUMENT_STATUS,
    OPEN_PDF,
    DOWNLOAD_PDF,
    UPDATE_METADATA,
    ACTIVATE_DOCUMENT,
    PUBLIKASI_DRAFT,
)
from app.schemas.document import PersetujuanPublikIn
from app.services.klasifikasi_service import periksa_publikasi_draft
from app.services.storage_service import StorageService, get_storage_service
from app.services.bidang_baku import normalisasi_bidang
from app.services.category_service import CategoryService
from app.services.placement_service import PlacementService
from app.services.naming_service import (
    NamingInput,
    is_metadata_sufficient,
    normalize_regulation_type,
    split_redundant_year,
)
from app.services.identity_service import fallback_identity_key
from app.services.duplicate_service import check_identity_duplicate
from app.services.version_service import get_versioning_details, recompute_status, is_accessible
from app.services.attachment_service import link_attachment, link_pending_children
from app.services.search_service import SearchService, SearchParams, SearchMode, SearchSort
from app.services.document_service import deactivate_document  # noqa: F401 — re-ekspor untuk compat skrip lama
from app.crawlers.url_utils import extract_regulation_year

logger = logging.getLogger("hero")
router = APIRouter()

_DOC_TITLE_MAX_LEN = Document.title.type.length or 255
_DOC_REG_NUM_MAX_LEN = Document.regulation_number.type.length or 100
_DOC_REG_TYPE_MAX_LEN = Document.regulation_type.type.length or 100
_DOC_BIDANG_MAX_LEN = Document.bidang.type.length or 150


class UpdateMetadataIn(BaseModel):
    title: Optional[str] = Field(None, max_length=_DOC_TITLE_MAX_LEN)
    regulation_number: Optional[str] = Field(None, max_length=_DOC_REG_NUM_MAX_LEN)
    regulation_type: Optional[str] = Field(None, max_length=_DOC_REG_TYPE_MAX_LEN)
    release_date: Optional[date] = None
    effective_date: Optional[date] = None
    regulation_year: Optional[int] = None
    bidang: Optional[str] = Field(None, max_length=_DOC_BIDANG_MAX_LEN)
    category_id: Optional[int] = None
    access_classification: Optional[KlasifikasiAkses] = None
    document_role: Optional[PeranDokumen] = None
    is_attachment: Optional[bool] = None
    parent_document_id: Optional[int] = None
    attachment_label: Optional[str] = Field(None, max_length=100)
    persetujuan_publik: Optional[PersetujuanPublikIn] = None


class VersionRelationItem(BaseModel):
    key: Optional[str] = None
    relasi: Optional[str] = None
    sebagian: Optional[bool] = None
    perubahan_ke: Optional[int] = None
    document_id: Optional[int] = None
    judul: Optional[str] = None
    access_classification: Optional[str] = None
    document_role: Optional[str] = None
    pasal_terkait: Optional[str] = None
    restricted: Optional[bool] = None


class DocumentVersionResponse(BaseModel):
    document_id: int
    identity_key: Optional[str] = None
    access_classification: Optional[str] = None
    document_role: Optional[str] = None
    status_keberlakuan: Optional[str] = None
    status_source: Optional[str] = None
    status_keterangan: Optional[str] = None
    jumlah_relasi: int = 0
    identity_key_kosong: bool = False
    induk: List[VersionRelationItem] = Field(default_factory=list)
    diubah_oleh: List[VersionRelationItem] = Field(default_factory=list)
    dicabut_oleh: List[VersionRelationItem] = Field(default_factory=list)
    mencabut: List[VersionRelationItem] = Field(default_factory=list)
    catatan: str


class ModeAnalysisDetail(BaseModel):
    dibuat: Optional[str] = None
    basi: bool = False
    ml_version: Optional[str] = None
    hasil: Optional[Dict[str, Any]] = None


class DocumentAnalysisComparisonResponse(BaseModel):
    document_id: int
    deterministik: Optional[ModeAnalysisDetail] = None
    ai: Optional[ModeAnalysisDetail] = None
    catatan: str


class AnalysisRunItemResponse(BaseModel):
    run_id: int
    kind: str
    dibuat: Optional[str] = None
    oleh: Optional[str] = None
    mode_diminta: str
    mode_dipakai: Optional[str] = None
    sumber: str
    segar: bool
    http_status: int
    error_code: Optional[str] = None
    ml_version: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    result_hash: Optional[str] = None
    ringkasan_output: Optional[Dict[str, Any]] = None
    duration_ms: Optional[int] = None
    fingerprint_sama_dengan_sekarang: bool


class AnalysisRunsListResponse(BaseModel):
    document_id: int
    total: int
    items: List[AnalysisRunItemResponse]
    catatan: str = "Draft / Rekomendasi — riwayat eksekusi analisa untuk penelusuran."


class AnalysisRunDetailResponse(AnalysisRunItemResponse):
    hasil: Optional[Dict[str, Any]] = None
    cara_ulang: str
    catatan: str = "Draft / Rekomendasi — riwayat eksekusi analisa untuk penelusuran."


@router.post(
    "/extract-metadata",
    response_model=ExtractedMetadataResponse,
    summary="Ekstraksi metadata otomatis dari file PDF",
    responses={
        401: {"description": "Autentikasi diperlukan"},
        403: {"description": "Izin tidak memadai"},
        413: {"description": "Ukuran berkas melebihi batas maksimal"},
        422: {"description": "Format atau isi berkas PDF tidak valid"},
    },
)
def extract_metadata(
    file: UploadFile = File(..., description="File PDF untuk diekstrak metadatanya"),
    current_user=Depends(perlu_izin(Izin.DOKUMEN_UNGGAH)),
):
    """
    Mengekstrak informasi metadata (Judul, Nomor, Jenis, Bidang/Sektor, Tanggal Terbit)
    secara otomatis dari halaman awal PDF tanpa menyimpannya ke database.
    """
    res = process_extract_metadata_upload(file)
    return ExtractedMetadataResponse(**res)


@router.get("/", summary="Daftar & pencarian dokumen regulasi")
def list_documents(
    q: Optional[str] = Query(None, description="Kata kunci pencarian"),
    mode: SearchMode = Query(SearchMode.phrase, description="Mode pencarian teks: phrase, all, web"),
    regulation_number: Optional[str] = Query(None, description="Filter nomor regulasi"),
    regulation_type: Optional[str] = Query(None, description="Filter jenis regulasi"),
    category_id: Optional[int] = Query(None, description="Filter ID kategori folder KB"),
    include_subcategories: bool = Query(True, description="Sertakan subkategori jika category_id diisi"),
    status_keberlakuan: Optional[List[StatusKeberlakuan]] = Query(None, description="Filter status keberlakuan (bisa berulang)"),
    document_role: Optional[PeranDokumen] = Query(None, description="Filter peran dokumen"),
    access_classification: Optional[KlasifikasiAkses] = Query(None, description="Filter klasifikasi akses"),
    processing_status: Optional[StatusPemrosesan] = Query(None, description="Filter status pemrosesan"),
    date_from: Optional[date] = Query(None, description="Filter tanggal rilis awal (inklusif)"),
    date_to: Optional[date] = Query(None, description="Filter tanggal rilis akhir (inklusif)"),
    year: Optional[int] = Query(None, description="Filter tahun rilis"),
    bidang: Optional[str] = Query(None, description="Filter sektor atau bidang regulasi (misal: Perbankan, BMKS)"),
    sort: Optional[SearchSort] = Query(None, description="Pengurutan hasil pencarian"),
    include_inactive: bool = Query(False, description="Tampilkan juga dokumen nonaktif jika true (default: false)"),
    duplikat: Optional[bool] = Query(None, description="Filter dokumen duplikat (dokumen dengan duplicate_of_id terisi)"),
    lampiran: Optional[bool] = Query(None, description="Filter dokumen lampiran (true: hanya lampiran, false: hanya non-lampiran)"),
    skip: int = Query(0, ge=0, description="Offset pagination"),
    limit: int = Query(20, ge=1, description="Batas dokumen per halaman (maks 100)"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """
    Mengembalikan daftar dokumen regulasi dengan pagination dan pencarian full-text / multi-filter.
    """
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from tidak boleh lebih besar dari date_to")

    effective_sort = sort
    if effective_sort is None:
        effective_sort = SearchSort.relevance if (q and q.strip()) else SearchSort.release_date_desc

    clamped_limit = min(max(1, limit), 100)

    params = SearchParams(
        q=q,
        mode=mode,
        regulation_number=regulation_number,
        regulation_type=regulation_type,
        category_id=category_id,
        include_subcategories=include_subcategories,
        status_keberlakuan=status_keberlakuan,
        document_role=document_role,
        access_classification=access_classification,
        processing_status=processing_status,
        date_from=date_from,
        date_to=date_to,
        year=year,
        bidang=bidang,
        sort=sort,
        include_inactive=include_inactive,
        duplikat=duplikat,
        lampiran=lampiran,
        skip=skip,
        limit=clamped_limit,
    )

    search_svc = SearchService(db)
    try:
        total, items = search_svc.search(params, user=current_user)
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve))

    return {
        "total": total,
        "items": items,
        "query": {
            "q": q,
            "mode": mode.value if hasattr(mode, "value") else str(mode),
            "regulation_number": regulation_number,
            "regulation_type": regulation_type,
            "category_id": category_id,
            "include_subcategories": include_subcategories,
            "status_keberlakuan": [s.value if hasattr(s, "value") else str(s) for s in status_keberlakuan] if status_keberlakuan else None,
            "document_role": document_role.value if document_role and hasattr(document_role, "value") else document_role,
            "access_classification": access_classification.value if access_classification and hasattr(access_classification, "value") else access_classification,
            "processing_status": processing_status.value if processing_status and hasattr(processing_status, "value") else processing_status,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "year": year,
            "bidang": bidang,
            "sort": effective_sort.value if hasattr(effective_sort, "value") else str(effective_sort),
            "include_inactive": include_inactive,
            "duplikat": duplikat,
            "lampiran": lampiran,
            "skip": skip,
            "limit": clamped_limit,
        },
    }


@router.post("/place-pending", summary="Tempatkan semua dokumen yang belum berada di kb/")
def place_pending_documents(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    current_user=Depends(perlu_izin(Izin.KB_KELOLA)),
):
    """
    Menjalankan penempatan berkas untuk dokumen-dokumen yang belum ditempatkan di kb/.
    """
    cat_svc = CategoryService(db)
    place_svc = PlacementService(db, storage, cat_svc, settings)

    actor_user_id = current_user.id if current_user and getattr(current_user, "id", None) else None
    client_ip = request.client.host if request.client else None

    results = place_svc.place_pending(limit=limit, actor_user_id=actor_user_id, ip_address=client_ip)

    placed_cnt = sum(1 for r in results if r.placed and r.reason in ("ditempatkan", "sudah_ditempatkan"))
    skipped_cnt = sum(1 for r in results if not r.placed and r.reason in ("metadata_belum_cukup", "sudah_ditempatkan"))
    failed_cnt = sum(1 for r in results if r.reason.startswith("gagal"))

    failed_documents = [
        {"document_id": r.document_id, "reason": r.reason}
        for r in results
        if r.reason and r.reason.startswith("gagal")
    ]

    return {
        "processed": len(results),
        "placed": placed_cnt,
        "skipped": skipped_cnt,
        "failed": failed_cnt,
        "failed_count": failed_cnt,
        "failed_documents": failed_documents,
        "results": [
            {
                "document_id": r.document_id,
                "placed": r.placed,
                "reason": r.reason,
                "old_path": r.old_path,
                "new_path": r.new_path,
                "category_id": r.category_id,
                "category_path": r.category_path,
            }
            for r in results
        ],
    }


@router.get("/needs-review", summary="Antrean dokumen yang memerlukan koreksi metadata manual")
def get_documents_needing_review(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _user=Depends(perlu_izin(Izin.METADATA_KOREKSI)),
):
    """
    Mengembalikan dokumen berstatus `perlu_koreksi`, ditambah dokumen berstatus `terindeks`
    yang memiliki field hasil ekstraksi dengan confidence di bawah threshold dan belum dikoreksi manual.
    """
    # Ambil dokumen dengan status perlu_koreksi ATAU (terindeks + metadata_corrected_at IS NULL + extraction_confidence IS NOT NULL)
    candidates = (
        db.query(Document)
        .filter(
            Document.is_active == True,
            or_(
                Document.processing_status == StatusPemrosesan.perlu_koreksi,
                and_(
                    Document.processing_status == StatusPemrosesan.terindeks,
                    Document.metadata_corrected_at.is_(None),
                    Document.extraction_confidence.isnot(None),
                ),
            )
        )
        .order_by(desc(Document.id))
        .all()
    )

    filtered_items = []
    for doc in candidates:
        low_conf = []
        if doc.extraction_confidence and isinstance(doc.extraction_confidence, dict):
            low_conf = [
                k for k, v in doc.extraction_confidence.items()
                if isinstance(v, (int, float)) and v < settings.metadata_confidence_threshold
            ]

        if doc.processing_status == StatusPemrosesan.perlu_koreksi or (doc.processing_status == StatusPemrosesan.terindeks and low_conf):
            filtered_items.append({
                "id": doc.id,
                "title": doc.title,
                "regulation_number": doc.regulation_number,
                "access_classification": doc.access_classification.value if hasattr(doc.access_classification, "value") else str(doc.access_classification) if doc.access_classification else None,
                "document_role": doc.document_role.value if hasattr(doc.document_role, "value") else str(doc.document_role) if doc.document_role else None,
                "low_confidence_fields": low_conf,
                "extraction_confidence": doc.extraction_confidence,
                "pdf_url": f"/api/v1/documents/{doc.id}/pdf",
                "processing_status": doc.processing_status,
                "created_at": doc.created_at,
            })

    total = len(filtered_items)
    paginated = filtered_items[skip : skip + limit]

    return {
        "total": total,
        "items": paginated,
    }


def _format_single_document_response(doc: Document, db: Session, current_user: Optional[Any] = None) -> Dict[str, Any]:
    """Helper untuk memformat detail dokumen tunggal dengan seluruh metadata Step 5."""
    top_articles = (
        db.query(Article)
        .filter(Article.document_id == doc.id, Article.parent_id.is_(None))
        .order_by(Article.order_index)
        .all()
    )

    legal_refs = (
        db.query(LegalReference)
        .filter(LegalReference.document_id == doc.id)
        .all()
    )

    cat_path = None
    if doc.category_id:
        cat = db.query(Category).filter(Category.id == doc.category_id).first()
        if cat:
            cat_svc = CategoryService(db)
            cat_path = cat_svc.path_of(cat)

    is_placed = bool(doc.file_path_pdf and doc.file_path_pdf.replace("\\", "/").startswith("kb/"))

    low_conf = []
    if doc.extraction_confidence and isinstance(doc.extraction_confidence, dict):
        low_conf = [
            k for k, v in doc.extraction_confidence.items()
            if isinstance(v, (int, float)) and v < settings.metadata_confidence_threshold
        ]

    lampiran_docs = (
        db.query(Document)
        .filter(
            Document.parent_document_id == doc.id,
            Document.is_active == True,  # noqa: E712
        )
        .order_by(Document.id.asc())
        .all()
    )
    lampiran_items = [
        {
            "document_id": c.id,
            "title": c.title,
            "attachment_label": c.attachment_label,
            "access_classification": c.access_classification.value if hasattr(c.access_classification, "value") else str(c.access_classification) if c.access_classification else None,
            "document_role": c.document_role.value if hasattr(c.document_role, "value") else str(c.document_role) if c.document_role else None,
        }
        for c in lampiran_docs
        if is_accessible(c, current_user)
    ]

    induk_data = None
    if getattr(doc, "is_attachment", False) and doc.parent_document_id:
        p_doc = (
            db.query(Document)
            .filter(Document.id == doc.parent_document_id, Document.is_active == True)  # noqa: E712
            .first()
        )
        if p_doc and is_accessible(p_doc, current_user):
            induk_data = {
                "document_id": p_doc.id,
                "title": p_doc.title,
                "status_keberlakuan": p_doc.status_keberlakuan.value if hasattr(p_doc.status_keberlakuan, "value") else str(p_doc.status_keberlakuan),
                "access_classification": p_doc.access_classification.value if hasattr(p_doc.access_classification, "value") else str(p_doc.access_classification) if p_doc.access_classification else None,
                "document_role": p_doc.document_role.value if hasattr(p_doc.document_role, "value") else str(p_doc.document_role) if p_doc.document_role else None,
            }

    return {
        "id": doc.id,
        "title": doc.title,
        "regulation_number": doc.regulation_number,
        "regulation_type": getattr(doc, "regulation_type", None),
        "release_date": doc.release_date,
        "effective_date": getattr(doc, "effective_date", None),
        "regulation_year": getattr(doc, "regulation_year", None),
        "bidang": getattr(doc, "bidang", None),
        "naming_format": getattr(doc, "naming_format", None),
        "naming_separator": getattr(doc, "naming_separator", None),
        "source_url": doc.source_url,
        "original_filename": getattr(doc, "original_filename", None),
        "file_path_pdf": doc.file_path_pdf,
        "standardized_filename": doc.standardized_filename,
        "access_classification": doc.access_classification,
        "document_role": doc.document_role,
        "status_keberlakuan": doc.status_keberlakuan,
        "status_source": getattr(doc, "status_source", None),
        "is_attachment": bool(getattr(doc, "is_attachment", False)),
        "parent_document_id": getattr(doc, "parent_document_id", None),
        "parent_identity_key": getattr(doc, "parent_identity_key", None),
        "attachment_label": getattr(doc, "attachment_label", None),
        "lampiran": lampiran_items,
        "induk": induk_data,
        "processing_status": doc.processing_status,
        "extraction_method": getattr(doc, "extraction_method", None),
        "extraction_engine": getattr(doc, "extraction_engine", None),
        "category_id": doc.category_id,
        "category_path": cat_path,
        "kategori_manual": bool(getattr(doc, "kategori_manual", False)),
        "is_placed": is_placed,
        "job_id": doc.job_id,
        "pdf_url": f"/api/v1/documents/{doc.id}/pdf",
        "text_url": f"/api/v1/documents/{doc.id}/text",
        "full_text_length": len(doc.full_text) if doc.full_text else 0,
        "extraction_confidence": doc.extraction_confidence,
        "low_confidence_fields": low_conf,
        "metadata_corrected_at": doc.metadata_corrected_at,
        "extracted_at": doc.extracted_at,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
        "is_active": getattr(doc, "is_active", True),
        "deactivated_at": getattr(doc, "deactivated_at", None),
        "deactivated_reason": getattr(doc, "deactivated_reason", None),
        "identity_key": getattr(doc, "identity_key", None),
        "page_count": getattr(doc, "page_count", None),
        "duplicate_of_id": getattr(doc, "duplicate_of_id", None),
        "articles": [
            {
                "id": a.id,
                "level": a.level,
                "chapter_title": a.chapter_title,
                "article_number": a.article_number,
                "content_text": a.content_text,
                "order_index": a.order_index,
                "page": a.page,
            }
            for a in top_articles
        ],
        "legal_references": [
            {
                "id": lr.id,
                "cited_text": lr.cited_text,
                "reference_type": lr.reference_type,
                "referenced_document_id": lr.referenced_document_id,
                "referenced_document_status": lr.referenced_document_status,
                "created_at": lr.created_at,
            }
            for lr in legal_refs
        ],
        "persetujuan_publik": {
            "disetujui_oleh": doc.publik_disetujui_oleh,
            "alasan": doc.publik_disetujui_alasan,
            "pada": doc.publik_disetujui_pada.isoformat() if doc.publik_disetujui_pada else None,
        } if (doc.publik_disetujui_oleh or doc.publik_disetujui_alasan or doc.publik_disetujui_pada) else None,
    }


@router.get(
    "/{document_id}",
    summary="Detail satu dokumen beserta pasalnya",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan"},
    },
)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """Mengembalikan detail lengkap dokumen beserta pasal level teratas, rujukan hukum, dan status penempatan KB."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")

    check_non_public_access(doc, current_user)

    return _format_single_document_response(doc, db, current_user=current_user)


@router.get(
    "/{document_id}/pdf",
    summary="Buka atau unduh berkas PDF asli",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen atau berkas fisik PDF tidak ditemukan"},
    },
)
def get_document_pdf(
    document_id: int,
    request: Request,
    download: bool = Query(False, description="Jika true, set Content-Disposition ke attachment"),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    current_user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """
    Mengembalikan berkas PDF asli dari penyimpanan.
    Mencatat audit OPEN_PDF atau DOWNLOAD_PDF.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")

    check_non_public_access(doc, current_user)

    if not doc.file_path_pdf or not storage.exists(doc.file_path_pdf):
        logger.error("Berkas PDF asli tidak ditemukan di penyimpanan untuk dokumen id=%s, path=%s", doc.id, doc.file_path_pdf)
        raise HTTPException(status_code=404, detail="Berkas PDF asli tidak ditemukan di penyimpanan.")

    abs_path = storage.absolute_path(doc.file_path_pdf)

    # Nama berkas
    fname = doc.standardized_filename or (f"{doc.title}.pdf" if doc.title else "dokumen.pdf")
    if not fname.lower().endswith(".pdf"):
        fname = f"{fname}.pdf"

    disp_type = "attachment" if download else "inline"
    encoded_fname = urllib.parse.quote(fname, safe="")
    ascii_fname = re.sub(r'[^\x20-\x7E]|["\\]', "_", fname)
    content_disp = f'{disp_type}; filename="{ascii_fname}"; filename*=UTF-8\'\'{encoded_fname}'

    actor_user_id = current_user.id if current_user and getattr(current_user, "id", None) else None
    client_ip = request.client.host if request.client else None

    action_type = DOWNLOAD_PDF if download else OPEN_PDF
    klasifikasi = (
        doc.access_classification.value
        if hasattr(doc.access_classification, "value")
        else str(doc.access_classification)
    )
    pdf_detail = {
        "document_id": doc.id,
        "judul": doc.title[:200] if doc.title else None,
        "nama_berkas": fname,
        "klasifikasi": klasifikasi,
    }
    page_param = request.query_params.get("page") or request.query_params.get("halaman")
    if page_param and page_param.isdigit():
        pdf_detail["halaman"] = int(page_param)

    record_audit(
        db,
        action=action_type,
        user_id=actor_user_id,
        target_resource=f"document:{doc.id}",
        detail=pdf_detail,
        ip_address=client_ip,
        commit=True,
    )

    return FileResponse(
        path=abs_path,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disp,
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get(
    "/{document_id}/text",
    summary="Membaca teks mentah dokumen",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan"},
    },
)
def get_document_text(
    document_id: int,
    offset: int = Query(0, ge=0, description="Offset karakter teks"),
    limit: int = Query(20000, ge=1, le=100000, description="Batas karakter yang diambil"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """
    Mengembalikan potongan teks mentah hasil ekstraksi dokumen lengkap.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")

    check_non_public_access(doc, current_user)

    full_text = doc.full_text or ""
    total_len = len(full_text)
    sliced_text = full_text[offset : offset + limit]

    return {
        "document_id": doc.id,
        "total_length": total_len,
        "offset": offset,
        "limit": limit,
        "text": sliced_text,
        "extraction_method": doc.extraction_method,
        "extraction_engine": doc.extraction_engine,
        "extracted_at": doc.extracted_at,
    }


class DraftMiripItem(BaseModel):
    document_id: int
    judul: str
    access_classification: Optional[str] = None
    document_role: Optional[str] = None
    diunggah: Optional[str] = None
    persen: float
    status: str


class DraftTerdekatItem(BaseModel):
    document_id: int
    persen: float


class RingkasPasal(BaseModel):
    sama: int = 0
    berubah: int = 0
    baru: int = 0
    dihapus: int = 0


class RincianPasal(BaseModel):
    pasal: str
    status: str
    persen: Optional[float] = None


class PerPasalDetail(BaseModel):
    dibanding_dengan: int
    ringkas: RingkasPasal
    pasal: List[RincianPasal]


class DraftKemiripanResponse(BaseModel):
    document_id: int
    ambang: float
    dibandingkan: int
    draft_mirip: List[DraftMiripItem]
    terdekat: Optional[DraftTerdekatItem] = None
    per_pasal: Optional[PerPasalDetail] = None
    catatan: Optional[str] = None


@router.get(
    "/{document_id}/kemiripan-draft",
    response_model=DraftKemiripanResponse,
    summary="Kemiripan draft berulang dan perbandingan per pasal",
    responses={
        403: {"description": "Akses dokumen non-publik ditolak / izin tidak memadai"},
        404: {"description": "Dokumen tidak ditemukan"},
        409: {"description": "Draft belum selesai diekstraksi"},
        422: {"description": "Dokumen bukan draft kajian"},
    },
)
def get_draft_similarity(
    document_id: int,
    ambang: Optional[float] = Query(None, ge=0.0, le=100.0, description="Ambang batas kemiripan (0-100 persen)"),
    limit: int = Query(5, ge=1, le=20, description="Batas jumlah draft mirip yang ditampilkan"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """
    Menghitung persentase kemiripan teks terhadap draft-draft kajian lain (Jaccard 5-gram shingle)
    dan membandingkan perbedaan per pasal jika kemiripan melampaui ambang.
    """
    from app.services.kemiripan_service import cari_kemiripan_draft

    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")

    check_non_public_access(doc, current_user)

    if doc.document_role != PeranDokumen.draft_kajian:
        raise HTTPException(
            status_code=422,
            detail="Kemiripan draft hanya untuk dokumen draft kajian",
        )

    if not doc.full_text or not doc.full_text.strip():
        raise HTTPException(
            status_code=409,
            detail="Draft belum selesai diekstraksi",
        )

    return cari_kemiripan_draft(
        db=db,
        doc=doc,
        user=current_user,
        ambang=ambang,
        limit=limit,
    )


@router.patch(
    "/{document_id}/metadata",
    response_model=DocumentMetadataPatchResponse,
    response_model_exclude_unset=True,
    summary="Koreksi metadata dokumen manual",
)
def patch_document_metadata(
    document_id: int,
    payload: UpdateMetadataIn,
    request: Request,
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    current_user=Depends(perlu_salah_satu_izin([Izin.METADATA_KOREKSI, Izin.DRAFT_PUBLIKASI])),
):
    """
    Melakukan koreksi metadata dokumen manual (US-21).
    Perubahan dicatat di audit log dan memicu relokasi/penamaan ulang berkas bila diperlukan.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail=f"Dokumen dengan ID {document_id} tidak ditemukan.")

    orig_regulation_type = doc.regulation_type
    orig_regulation_number = doc.regulation_number
    orig_regulation_year = doc.regulation_year
    orig_identity_key = doc.identity_key

    fields_set = payload.model_fields_set
    if not fields_set:
        raise HTTPException(status_code=422, detail="Minimal satu field metadata harus dikirim.")

    # Validasi publikasi draft kajian (Langkah 35, FR-SCR-04a)
    target_role = payload.document_role if "document_role" in fields_set else doc.document_role
    target_class = payload.access_classification if "access_classification" in fields_set else doc.access_classification
    target_role_str = target_role.value if hasattr(target_role, "value") else str(target_role or "")
    target_class_str = target_class.value if hasattr(target_class, "value") else str(target_class or "")
    is_target_draft_publik = (target_role_str == "draft_kajian" and target_class_str == "publik")

    # Aturan rapat 10 Nov 2026: draft_kajian tidak boleh diubah menjadi publik.
    if ("access_classification" in fields_set or "document_role" in fields_set) and is_target_draft_publik:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "draft_publik_tidak_diizinkan",
                "message": "Dokumen draf kajian tidak boleh diubah menjadi publik. Draf kajian selalu non-publik.",
            },
        )

    # Aturan otorisasi Langkah 35b:
    # Bila pengguna TIDAK punya METADATA_KOREKSI (hanya DRAFT_PUBLIKASI),
    # field yang dikirim hanya boleh subset dari {"access_classification", "persetujuan_publik"}
    # DAN hasil akhirnya harus draft_kajian + publik.
    if current_user is not None and settings.auth_enabled:
        if not punya_izin(current_user, Izin.METADATA_KOREKSI):
            allowed_fields = {"access_classification", "persetujuan_publik"}
            if not fields_set.issubset(allowed_fields) or not is_target_draft_publik:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "code": "akses_ditolak",
                        "izin": Izin.METADATA_KOREKSI.value,
                        "peran": str(getattr(current_user, "role", "")),
                        "message": f"Akun Anda tidak memiliki izin {Izin.METADATA_KOREKSI.value} untuk aksi ini.",
                    },
                )

    # Validasi
    if "title" in fields_set:
        if payload.title is None or not payload.title.strip():
            raise HTTPException(status_code=422, detail="Judul dokumen tidak boleh kosong atau null.")

    if "access_classification" in fields_set:
        if payload.access_classification is None:
            raise HTTPException(status_code=422, detail="Klasifikasi akses tidak boleh null.")

    if "release_date" in fields_set and payload.release_date is not None:
        if payload.release_date > date.today():
            raise HTTPException(status_code=422, detail="Tanggal rilis tidak boleh melebihi hari ini.")

    if "category_id" in fields_set and payload.category_id is not None:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=404, detail=f"Kategori dengan ID {payload.category_id} tidak ditemukan.")

    if "parent_document_id" in fields_set:
        pid = payload.parent_document_id
        if pid is not None:
            if pid == doc.id:
                raise HTTPException(status_code=422, detail="Dokumen tidak dapat menjadi induk dirinya sendiri.")
            parent_doc = db.query(Document).filter(Document.id == pid).first()
            if not parent_doc:
                raise HTTPException(status_code=422, detail=f"Dokumen induk dengan ID {pid} tidak ditemukan.")
            if getattr(parent_doc, "is_attachment", False):
                raise HTTPException(status_code=422, detail="Dokumen induk tidak boleh berupa lampiran.")

    # Validasi publikasi draft kajian (Langkah 35, FR-SCR-04a)
    persetujuan_data = None
    if is_target_draft_publik:
        wajib_persetujuan = (
            doc.publik_disetujui_pada is None
            or "document_role" in fields_set
            or "access_classification" in fields_set
        )
        if wajib_persetujuan or payload.persetujuan_publik is not None:
            persetujuan_data = periksa_publikasi_draft(
                peran=target_role_str,
                klasifikasi=target_class_str,
                persetujuan=payload.persetujuan_publik,
                user=current_user,
            )

    # Catat perubahan diff
    before_dict = {}
    after_dict = {}
    changed_fields = []

    year_from_number = None

    for field in fields_set:
        if field in ("is_attachment", "parent_document_id", "attachment_label", "persetujuan_publik"):
            continue

        current_val = getattr(doc, field)
        new_val = getattr(payload, field)

        if field == "regulation_type" and new_val is not None:
            new_val = normalize_regulation_type(new_val)
        if field == "title" and new_val is not None:
            new_val = new_val.strip()
        if field == "regulation_number" and new_val is not None:
            clean_num, year_from_num = split_redundant_year(new_val)
            new_val = clean_num
            year_from_number = year_from_num
        if field == "bidang" and new_val is not None:
            new_val = normalisasi_bidang(new_val)  # kode kategori baku (#275)

        if current_val != new_val:
            changed_fields.append(field)
            before_dict[field] = current_val.isoformat() if isinstance(current_val, (date, datetime)) else (current_val.value if hasattr(current_val, "value") else current_val)
            after_dict[field] = new_val.isoformat() if isinstance(new_val, (date, datetime)) else (new_val.value if hasattr(new_val, "value") else new_val)
            setattr(doc, field, new_val)

    # Tangani persetujuan publik draft kajian
    if is_target_draft_publik and persetujuan_data:
        if doc.publik_disetujui_oleh != persetujuan_data["disetujui_oleh"]:
            changed_fields.append("publik_disetujui_oleh")
            before_dict["publik_disetujui_oleh"] = doc.publik_disetujui_oleh
            after_dict["publik_disetujui_oleh"] = persetujuan_data["disetujui_oleh"]
            doc.publik_disetujui_oleh = persetujuan_data["disetujui_oleh"]
        if doc.publik_disetujui_alasan != persetujuan_data["alasan"]:
            changed_fields.append("publik_disetujui_alasan")
            before_dict["publik_disetujui_alasan"] = doc.publik_disetujui_alasan
            after_dict["publik_disetujui_alasan"] = persetujuan_data["alasan"]
            doc.publik_disetujui_alasan = persetujuan_data["alasan"]
        changed_fields.append("publik_disetujui_pada")
        before_dict["publik_disetujui_pada"] = doc.publik_disetujui_pada.isoformat() if doc.publik_disetujui_pada else None
        after_dict["publik_disetujui_pada"] = persetujuan_data["pada"].isoformat()
        doc.publik_disetujui_pada = persetujuan_data["pada"]
    elif not is_target_draft_publik:
        # Dokumen keluar dari kombinasi draft+publik -> kosongkan 3 kolom persetujuan
        if doc.publik_disetujui_oleh is not None:
            changed_fields.append("publik_disetujui_oleh")
            before_dict["publik_disetujui_oleh"] = doc.publik_disetujui_oleh
            after_dict["publik_disetujui_oleh"] = None
            doc.publik_disetujui_oleh = None
        if doc.publik_disetujui_alasan is not None:
            changed_fields.append("publik_disetujui_alasan")
            before_dict["publik_disetujui_alasan"] = doc.publik_disetujui_alasan
            after_dict["publik_disetujui_alasan"] = None
            doc.publik_disetujui_alasan = None
        if doc.publik_disetujui_pada is not None:
            changed_fields.append("publik_disetujui_pada")
            before_dict["publik_disetujui_pada"] = doc.publik_disetujui_pada.isoformat()
            after_dict["publik_disetujui_pada"] = None
            doc.publik_disetujui_pada = None

    # Tangani penanda kategori_manual
    if "category_id" in fields_set:
        if payload.category_id is not None:
            doc.kategori_manual = True
        else:
            doc.kategori_manual = False
            doc.category_id = None
            if "category_id" not in changed_fields:
                changed_fields.append("category_id")

    # Tangani field lampiran khusus
    if "is_attachment" in fields_set:
        new_is_att = bool(payload.is_attachment)
        if doc.is_attachment != new_is_att:
            changed_fields.append("is_attachment")
            before_dict["is_attachment"] = doc.is_attachment
            after_dict["is_attachment"] = new_is_att
            doc.is_attachment = new_is_att

        if not new_is_att:
            # Kosongkan parent_document_id, parent_identity_key, dan attachment_label bila is_attachment=false
            if doc.parent_document_id is not None:
                changed_fields.append("parent_document_id")
                before_dict["parent_document_id"] = doc.parent_document_id
                after_dict["parent_document_id"] = None
                doc.parent_document_id = None
            if doc.parent_identity_key is not None:
                doc.parent_identity_key = None
            if doc.attachment_label is not None:
                changed_fields.append("attachment_label")
                before_dict["attachment_label"] = doc.attachment_label
                after_dict["attachment_label"] = None
                doc.attachment_label = None

    if "parent_document_id" in fields_set:
        pid = payload.parent_document_id
        if pid is not None:
            parent_doc = db.query(Document).filter(Document.id == pid).first()
            if doc.parent_document_id != pid:
                changed_fields.append("parent_document_id")
                before_dict["parent_document_id"] = doc.parent_document_id
                after_dict["parent_document_id"] = pid
                doc.parent_document_id = pid
            doc.parent_identity_key = parent_doc.identity_key if parent_doc else None
            doc.is_attachment = True
            doc.identity_key = None
        else:
            if doc.parent_document_id is not None:
                changed_fields.append("parent_document_id")
                before_dict["parent_document_id"] = doc.parent_document_id
                after_dict["parent_document_id"] = None
                doc.parent_document_id = None
            doc.parent_identity_key = None

    if "attachment_label" in fields_set:
        new_lbl = payload.attachment_label.strip() if payload.attachment_label else None
        if doc.attachment_label != new_lbl:
            changed_fields.append("attachment_label")
            before_dict["attachment_label"] = doc.attachment_label
            after_dict["attachment_label"] = new_lbl
            doc.attachment_label = new_lbl

    # Tangani regulation_year bila tidak sedang diisi di payload:
    if "regulation_year" not in fields_set:
        if year_from_number is not None:
            if doc.regulation_year is None:
                doc.regulation_year = year_from_number
                if "regulation_year" not in changed_fields:
                    changed_fields.append("regulation_year")
                before_dict["regulation_year"] = None
                after_dict["regulation_year"] = year_from_number
            elif doc.regulation_year != year_from_number:
                logger.warning(
                    "Tahun dari nomor regulasi (%s) berbeda dengan regulation_year dokumen (%s) pada dokumen id %s; regulation_year tidak ditimpa.",
                    year_from_number,
                    doc.regulation_year,
                    doc.id,
                )
        else:
            if any(f in changed_fields for f in ("regulation_number", "title", "release_date")):
                inferred_yr = extract_regulation_year(
                    regulation_number=doc.regulation_number,
                    title=doc.title,
                    filename=doc.original_filename,
                    release_date=doc.release_date,
                )
                if inferred_yr is not None:
                    if doc.regulation_year != inferred_yr:
                        old_yr = doc.regulation_year
                        doc.regulation_year = inferred_yr
                        if "regulation_year" not in changed_fields:
                            changed_fields.append("regulation_year")
                        before_dict["regulation_year"] = old_yr
                        after_dict["regulation_year"] = inferred_yr
    else:
        # Jika regulation_year diisi manual di payload dan nomor juga punya tahun yang berbeda
        if year_from_number is not None and doc.regulation_year is not None and doc.regulation_year != year_from_number:
            logger.warning(
                "Tahun dari nomor regulasi (%s) berbeda dengan regulation_year yang diisi pengguna (%s) pada dokumen id %s; isian pengguna dipertahankan.",
                year_from_number,
                doc.regulation_year,
                doc.id,
            )

    actor_user_id = current_user.id if current_user and getattr(current_user, "id", None) else None
    client_ip = request.client.host if request.client else None

    doc.metadata_corrected_at = datetime.now(timezone.utc)
    doc.metadata_corrected_by = actor_user_id

    # Hitung ulang identity_key bila salah satu dari regulation_type, regulation_number, atau regulation_year berubah
    identity_fields_changed = (
        doc.regulation_type != orig_regulation_type
        or doc.regulation_number != orig_regulation_number
        or doc.regulation_year != orig_regulation_year
    )
    if identity_fields_changed:
        if doc.is_attachment:
            doc.identity_key = None
        else:
            new_key = fallback_identity_key(
                regulation_type=doc.regulation_type,
                regulation_number=doc.regulation_number,
                regulation_year=doc.regulation_year,
            )
            doc.identity_key = new_key
    elif doc.is_attachment:
        doc.identity_key = None

    # Jejak pergeseran kunci (Temuan UAT No 1): kunci kanonik bisa bergeser pada data yang tidak konsisten
    # (tahun kolom != tahun di nomor, jenis salah label). Catat di audit UPDATE_METADATA dan log.
    identity_key_berubah = doc.identity_key != orig_identity_key
    if identity_key_berubah:
        before_dict["identity_key"] = orig_identity_key
        after_dict["identity_key"] = doc.identity_key
        logger.info(
            "[Identitas] Koreksi metadata dokumen ID %s: identity_key %r -> %r",
            doc.id,
            orig_identity_key,
            doc.identity_key,
        )

    # Cek kecukupan metadata
    naming_inp = NamingInput(
        regulation_number=doc.regulation_number,
        title=doc.title,
        regulation_type=doc.regulation_type,
        release_date=doc.release_date,
        bidang=doc.bidang,
        original_filename=doc.original_filename,
        regulation_year=doc.regulation_year,
    )
    is_suff = is_metadata_sufficient(naming_inp)

    # Transisi status pemrosesan
    if doc.processing_status in (StatusPemrosesan.perlu_koreksi, StatusPemrosesan.diterima):
        if doc.full_text and doc.full_text.strip() and is_suff:
            doc.processing_status = StatusPemrosesan.terindeks

    # Placement / Relokasi jika field penamaan/kategori berubah
    placement_fields = {"title", "regulation_number", "regulation_type", "release_date", "regulation_year", "category_id", "document_role", "bidang"}
    placement_info = None

    if any(f in changed_fields for f in placement_fields):
        if is_suff:
            cat_svc = CategoryService(db)
            place_svc = PlacementService(db, storage, cat_svc, settings)
            place_res = place_svc.place(doc, force=True, actor_user_id=actor_user_id, ip_address=client_ip)
            if not place_res.placed and place_res.reason and place_res.reason.startswith("gagal"):
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={
                        "code": "penempatan_gagal",
                        "message": place_res.reason,
                    },
                )
            placement_info = {
                "document_id": place_res.document_id,
                "placed": place_res.placed,
                "reason": place_res.reason,
                "old_path": place_res.old_path,
                "new_path": place_res.new_path,
                "category_id": place_res.category_id,
                "category_path": place_res.category_path,
            }
        else:
            cat_svc = CategoryService(db)
            curr_cat = db.query(Category).filter(Category.id == doc.category_id).first() if doc.category_id else None
            curr_path = cat_svc.path_of(curr_cat) if curr_cat else []
            placement_info = {
                "placed": False,
                "reason": "metadata_belum_cukup",
                "category_id": doc.category_id,
                "category_path": curr_path,
            }

    # Audit log
    if changed_fields or identity_key_berubah:
        record_audit(
            db,
            action=UPDATE_METADATA,
            user_id=actor_user_id,
            target_resource=f"document:{doc.id}",
            detail={"before": before_dict, "after": after_dict},
            ip_address=client_ip,
            commit=False,
        )

    if is_target_draft_publik and persetujuan_data:
        record_audit(
            db,
            action=PUBLIKASI_DRAFT,
            user_id=actor_user_id,
            target_resource=f"document:{doc.id}",
            detail={
                "document_id": doc.id,
                "disetujui_oleh": doc.publik_disetujui_oleh,
                "alasan": doc.publik_disetujui_alasan,
                "jalur": "koreksi_metadata",
            },
            ip_address=client_ip,
            commit=False,
        )

    db.commit()

    # Penautan lampiran dalam transaksi mandiri
    try:
        if doc.is_attachment:
            link_attachment(db, doc)
        else:
            link_pending_children(db, doc)
        db.commit()
    except Exception as att_exc:
        db.rollback()
        logger.exception("Galat penautan lampiran pada koreksi metadata dokumen ID %s: %s", doc.id, att_exc)

    # Cek duplikat identitas dalam transaksi mandiri setelah koreksi & penempatan sukses di-commit (hanya non-lampiran)
    duplicate_info = None
    if not doc.is_attachment and identity_fields_changed and doc.identity_key:
        try:
            dup_res = check_identity_duplicate(db, doc, actor_user_id=actor_user_id)
            if dup_res:
                db.commit()
                duplicate_info = dup_res.model_dump()
        except Exception as exc:
            db.rollback()
            logger.exception(
                "Galat tak terduga saat cek duplikat identitas pada koreksi metadata dokumen ID %s: %s",
                doc.id,
                exc,
            )
            duplicate_info = None

    try:
        recompute_status(db, doc)
    except Exception as rec_exc:
        logger.exception(
            "Galat tak terduga saat hitung ulang status relasi pada koreksi metadata dokumen ID %s: %s",
            doc.id,
            rec_exc,
        )

    db.refresh(doc)

    formatted = _format_single_document_response(doc, db, current_user=current_user)
    formatted["changed_fields"] = changed_fields
    formatted["placement"] = placement_info
    formatted["duplikat"] = duplicate_info
    return formatted


@router.post("/{document_id}/place", summary="Pemicu penempatan folder KB dokumen")
def place_document(
    document_id: int,
    request: Request,
    force: bool = Query(False, description="Paksa tempatkan ulang meski sudah di bawah kb/"),
    db: Session = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
    current_user=Depends(perlu_izin(Izin.KB_KELOLA)),
):
    """
    Memicu proses penamaan baku dan pemindahan dokumen ke folder kategori KB.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dokumen dengan ID {document_id} tidak ditemukan.",
        )

    cat_svc = CategoryService(db)
    place_svc = PlacementService(db, storage, cat_svc, settings)

    actor_user_id = current_user.id if current_user and getattr(current_user, "id", None) else None
    client_ip = request.client.host if request.client else None

    res = place_svc.place(doc, force=force, actor_user_id=actor_user_id, ip_address=client_ip)

    if not res.placed and res.reason and res.reason.startswith("gagal"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "penempatan_gagal",
                "message": res.reason,
            },
        )

    return {
        "document_id": res.document_id,
        "placed": res.placed,
        "reason": res.reason,
        "old_path": res.old_path,
        "new_path": res.new_path,
        "category_id": res.category_id,
        "category_path": res.category_path,
    }


@router.put(
    "/{document_id}/status",
    response_model=UpdateDocumentStatusResponse,
    summary="Update status keberlakuan dokumen regulasi",
    description=(
        "Memperbarui kolom `status_keberlakuan` pada dokumen yang dipilih. "
        "Jika status diubah menjadi **`dicabut`** atau **`diubah`** dan "
        "`revoking_document_id` disertakan, endpoint akan otomatis membuat "
        "entri baru di tabel `legal_references` yang mencatat hubungan "
        "pencabutan/perubahan antar dokumen."
    ),
)
def update_document_status(
    document_id: int,
    payload: UpdateDocumentStatusIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.STATUS_UBAH)),
) -> UpdateDocumentStatusResponse:
    """
    Langkah:
    1. Cari dokumen; 404 jika tidak ada.
    2. Jika revoking_document_id disertakan, validasi dokumen pencabut ada.
    3. Update status_keberlakuan.
    4. Jika status dicabut/diubah + revoking_document_id ada → buat LegalReference.
    5. db.commit() dan kembalikan detail.
    """
    # 1. Cari dokumen target
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail=f"Dokumen dengan id={document_id} tidak ditemukan")

    # 2. Validasi dokumen pencabut jika diberikan
    revoking_doc = None
    if payload.revoking_document_id is not None:
        revoking_doc = db.query(Document).filter(
            Document.id == payload.revoking_document_id
        ).first()
        if not revoking_doc:
            raise HTTPException(
                status_code=404,
                detail=f"Dokumen pencabut/pengubah dengan id={payload.revoking_document_id} tidak ditemukan",
            )

    try:
        before_status = (
            doc.status_keberlakuan.value
            if hasattr(doc.status_keberlakuan, "value")
            else str(doc.status_keberlakuan)
        )
        before_source = doc.status_source

        # 3. Update status keberlakuan
        doc.status_keberlakuan = payload.status_keberlakuan
        doc.status_source = "manual"

        # 4. Buat LegalReference jika status dicabut/diubah dan revoking_document_id ada
        legal_ref: LegalReference | None = None
        statuses_needing_ref = {StatusKeberlakuan.dicabut, StatusKeberlakuan.diubah}

        if payload.status_keberlakuan in statuses_needing_ref and revoking_doc is not None:
            ref_type = (
                JenisRujukan.pencabutan
                if payload.status_keberlakuan == StatusKeberlakuan.dicabut
                else JenisRujukan.perubahan
            )

            revoking_label = revoking_doc.regulation_number or revoking_doc.title
            target_label = doc.regulation_number or doc.title
            action_word = "mencabut" if ref_type == JenisRujukan.pencabutan else "mengubah"
            cited_text = f"{revoking_label} {action_word} {target_label}"

            legal_ref = LegalReference(
                document_id=document_id,
                cited_text=cited_text,
                referenced_document_id=payload.revoking_document_id,
                referenced_document_status=payload.status_keberlakuan,
                reference_type=ref_type,
            )
            db.add(legal_ref)

        actor_user_id = current_user.id if current_user and getattr(current_user, "id", None) else None
        client_ip = request.client.host if request.client else None

        after_status = (
            payload.status_keberlakuan.value
            if hasattr(payload.status_keberlakuan, "value")
            else str(payload.status_keberlakuan)
        )
        after_source = "manual"

        status_detail = {
            "before": {
                "status_keberlakuan": before_status,
                "status_source": before_source,
            },
            "after": {
                "status_keberlakuan": after_status,
                "status_source": after_source,
            },
        }
        if revoking_doc is not None:
            status_detail["dokumen_pencabut"] = {
                "id": revoking_doc.id,
                "label": revoking_doc.regulation_number or revoking_doc.title,
            }
        if legal_ref is not None:
            status_detail["jenis_rujukan"] = (
                legal_ref.reference_type.value
                if hasattr(legal_ref.reference_type, "value")
                else str(legal_ref.reference_type)
            )
        if getattr(payload, "alasan", None):
            status_detail["alasan"] = payload.alasan

        record_audit(
            db,
            action=UPDATE_DOCUMENT_STATUS,
            user_id=actor_user_id,
            target_resource=f"document:{doc.id}",
            detail=status_detail,
            ip_address=client_ip,
            commit=False,
        )

        db.commit()
        db.refresh(doc)
        if legal_ref is not None:
            db.refresh(legal_ref)

    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Gagal memperbarui status dokumen: {str(exc)}",
        )

    ref_created = legal_ref is not None
    status_label = payload.status_keberlakuan.value
    doc_label = doc.regulation_number or doc.title

    if ref_created:
        revoking_label = revoking_doc.regulation_number or revoking_doc.title  # type: ignore[union-attr]
        action_word = "dicabut" if payload.status_keberlakuan == StatusKeberlakuan.dicabut else "diubah"
        message = (
            f"Dokumen '{doc_label}' berhasil ditandai sebagai '{status_label}' "
            f"oleh '{revoking_label}'. LegalReference id={legal_ref.id} dibuat."
        )
    else:
        message = f"Status dokumen '{doc_label}' berhasil diperbarui menjadi '{status_label}'."

    return UpdateDocumentStatusResponse(
        status="ok",
        document_id=doc.id,
        status_keberlakuan=status_label,
        status_source=doc.status_source,
        legal_reference_created=ref_created,
        legal_reference_id=legal_ref.id if legal_ref else None,
        message=message,
    )


# deactivate_document dipindahkan ke app/services/document_service.py (Langkah 37).
# Fungsi tetap tersedia di modul ini lewat impor di atas untuk kompatibilitas balik.


@router.put(
    "/{document_id}/active",
    response_model=UpdateDocumentActiveResponse,
    summary="Aktifkan atau nonaktifkan dokumen regulasi",
)
def update_document_active(
    document_id: int,
    payload: UpdateDocumentActiveIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.KB_KELOLA)),
) -> UpdateDocumentActiveResponse:
    """
    Mengaktifkan atau menonaktifkan dokumen regulasi secara administratif (US-30 / FR-KB-08).

    Perbedaan status keberlakuan vs status aktif:
    - Dicabut/Diubah (`status_keberlakuan`) adalah status HUKUM: dokumen tetap tampil di Knowledge Base dengan penanda keberlakuan.
    - Nonaktif (`is_active`) adalah keputusan ADMINISTRATIF Admin KB (misalnya salah unggah, bukan dokumen regulasi, atau duplikat berbeda hash).
      Dokumen nonaktif disembunyikan dari Knowledge Base dan statistik, tetapi tidak dihapus dan dapat diaktifkan kembali. Berkas fisik PDF tidak dipindah dan tidak dihapus.

    Validasi & Perilaku:
    - Jika `is_active == False`, `reason` wajib diisi minimal 5 karakter (divalidasi oleh skema).
    - Jika `document_id` tidak ditemukan, kembalikan 404.
    - Jika status saat ini sama dengan `payload.is_active` (idempoten), kembalikan 200 dengan `changed: False` tanpa entri audit baru.
    - Jika berubah status:
      - Menonaktifkan (`is_active=False`): isi `deactivated_at`, `deactivated_reason`, `deactivated_by` (`current_user.id` jika ada).
      - Mengaktifkan (`is_active=True`): kosongkan `deactivated_at`, `deactivated_reason`, `deactivated_by`.
      - Catat audit: `DEACTIVATE_DOCUMENT` atau `ACTIVATE_DOCUMENT` dengan detail `reason`, `before.is_active`, dan `after.is_active`.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(
            status_code=404,
            detail=f"Dokumen dengan id={document_id} tidak ditemukan",
        )

    current_active = bool(doc.is_active)
    target_active = bool(payload.is_active)

    # Idempoten: status sama dengan yang diminta
    if current_active == target_active:
        return UpdateDocumentActiveResponse(
            document_id=doc.id,
            is_active=doc.is_active,
            changed=False,
            deactivated_at=doc.deactivated_at,
            deactivated_reason=doc.deactivated_reason,
            message=(
                f"Dokumen sudah dalam status {'aktif' if target_active else 'nonaktif'}. "
                "Tidak ada perubahan."
            ),
        )

    # Perubahan status
    before_state = {"is_active": current_active}
    clean_reason = payload.reason.strip() if payload.reason else None

    actor_user_id = getattr(current_user, "id", None) if current_user else None
    client_ip = request.client.host if request.client else None

    if not target_active:
        # Menonaktifkan via helper
        deactivate_document(
            db,
            doc,
            reason=clean_reason or "",
            user_id=actor_user_id,
            ip_address=client_ip,
            commit=False,
        )
        msg = f"Dokumen #{doc.id} ('{doc.regulation_number or doc.title}') berhasil dinonaktifkan."
    else:
        # Mengaktifkan kembali
        doc.is_active = True
        doc.deactivated_at = None
        doc.deactivated_reason = None
        doc.deactivated_by = None
        action = ACTIVATE_DOCUMENT
        msg = f"Dokumen #{doc.id} ('{doc.regulation_number or doc.title}') berhasil diaktifkan kembali."

        record_audit(
            db,
            action=action,
            user_id=actor_user_id,
            target_resource=f"document:{doc.id}",
            detail={
                "reason": clean_reason,
                "before": before_state,
                "after": {"is_active": True},
            },
            ip_address=client_ip,
            commit=False,
        )

    db.commit()
    db.refresh(doc)

    return UpdateDocumentActiveResponse(
        document_id=doc.id,
        is_active=doc.is_active,
        changed=True,
        deactivated_at=doc.deactivated_at,
        deactivated_reason=doc.deactivated_reason,
        message=msg,
    )


@router.get(
    "/{document_id}/versi",
    response_model=DocumentVersionResponse,
    summary="Lihat relasi dan riwayat versi dokumen (mengubah, mencabut, induk, dicabut oleh)",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan"},
    },
)
def get_document_version(
    document_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """
    Mengembalikan informasi versioning dokumen berdasarkan relasi graf hukum (Langkah 18).
    - induk: peraturan yang diubah oleh dokumen ini
    - diubah_oleh: peraturan yang mengubah dokumen ini (dengan urutan perubahan_ke)
    - dicabut_oleh: peraturan yang mencabut dokumen ini
    - mencabut: peraturan yang dicabut oleh dokumen ini
    """
    doc = db.query(Document).filter(Document.id == document_id, Document.is_active == True).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")

    check_non_public_access(doc, current_user)

    return get_versioning_details(db, doc, current_user=current_user)


@router.get(
    "/{document_id}/analisa/banding",
    response_model=DocumentAnalysisComparisonResponse,
    summary="Bandingkan hasil analisa deterministik dan AI berdampingan (US-05 #49)",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan atau nonaktif"},
    },
)
def get_document_analysis_comparison(
    document_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.ANALISA_JALANKAN)),
):
    """
    Mengembalikan hasil analisa deterministik dan hasil AI yang tersimpan secara terpisah
    untuk perbandingan berdampingan (US-05).
    Data hanya dibaca dari penyimpanan lokal (tanpa memanggil layanan ML).
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if not doc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "dokumen_nonaktif", "message": "Dokumen tidak aktif / telah dinonaktifkan."},
        )

    check_non_public_access(doc, current_user)

    from app.routers.ml_gateway import allowed_document_ids, saring_rujukan
    from app.services.analysis_result_service import get_analysis_comparison

    allowed_ids = allowed_document_ids(db, user=current_user)
    return get_analysis_comparison(db, doc, allowed_ids, saring_rujukan)


@router.get(
    "/{document_id}/analisa/riwayat",
    response_model=AnalysisRunsListResponse,
    summary="Riwayat eksekusi analisa dan harmonisasi regulasi (US-10 #56)",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan atau nonaktif"},
    },
)
def get_document_analysis_runs(
    document_id: int,
    kind: Optional[Literal["analisa", "harmonisasi"]] = Query(None, description="Filter jenis analisa"),
    mode: Optional[Literal["deterministik", "ai"]] = Query(None, description="Filter mode yang dipakai"),
    skip: int = Query(0, ge=0, description="Offset pagination"),
    limit: int = Query(20, ge=1, le=100, description="Batas jumlah per halaman"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.ANALISA_JALANKAN)),
):
    """
    Mengembalikan riwayat eksekusi analisa dan harmonisasi (append-only) untuk suatu dokumen.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if not doc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "dokumen_nonaktif", "message": "Dokumen tidak aktif / telah dinonaktifkan."},
        )

    check_non_public_access(doc, current_user)

    from app.services.analysis_run_service import get_analysis_runs_list

    return get_analysis_runs_list(db, doc, kind=kind, mode=mode, skip=skip, limit=limit)


@router.get(
    "/{document_id}/analisa/riwayat/{run_id}",
    response_model=AnalysisRunDetailResponse,
    summary="Detail satu riwayat eksekusi analisa beserta output mentah tersaring (US-10 #56)",
    responses={
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan, nonaktif, atau run_id tidak valid"},
    },
)
def get_document_analysis_run_detail(
    document_id: int,
    run_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.ANALISA_JALANKAN)),
):
    """
    Mengembalikan detail satu eksekusi analisa beserta output mentah (diresolusi melalui result_hash bila cache),
    disaring sesuai hak akses dokumen terkini, dan petunjuk cara_ulang.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if not doc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "dokumen_nonaktif", "message": "Dokumen tidak aktif / telah dinonaktifkan."},
        )

    check_non_public_access(doc, current_user)

    from app.routers.ml_gateway import allowed_document_ids, saring_rujukan
    from app.services.analysis_run_service import get_analysis_run_detail

    allowed_ids = allowed_document_ids(db, user=current_user)
    return get_analysis_run_detail(
        db=db,
        doc=doc,
        run_id=run_id,
        allowed_ids=allowed_ids,
        saring_rujukan_fn=saring_rujukan,
    )


@router.get(
    "/{document_id}/analisa/ekspor",
    summary="Ekspor hasil analisa regulasi (DOCX, CSV, JSON) (US-40 #62)",
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document": {},
                "text/csv": {},
                "application/json": {},
            },
            "description": "Berkas ekspor hasil analisa dalam format DOCX, CSV, atau JSON.",
        },
        403: {"description": "Dokumen non-publik memerlukan autentikasi aktif"},
        404: {"description": "Dokumen tidak ditemukan, belum dianalisa, atau run_id tidak valid"},
    },
)
def export_document_analysis(
    document_id: int,
    request: Request,
    format: Literal["docx", "csv", "json"] = Query("docx", description="Format berkas ekspor"),
    mode: Literal["deterministik", "ai"] = Query("deterministik", description="Mode analisa (dipakai bila run_id kosong)"),
    run_id: Optional[int] = Query(None, description="ID eksekusi tertentu dari riwayat analisa"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin(Izin.ANALISA_EKSPOR)),
):
    """
    Mengekspor hasil analisa regulasi (summary, Key Takeaways, rujukan pasal, metadata)
    ke berkas DOCX, CSV, atau JSON langsung dari data lokal (tanpa memanggil ML).
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if not doc.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "dokumen_nonaktif", "message": "Dokumen tidak aktif / telah dinonaktifkan."},
        )

    check_non_public_access(doc, current_user)

    from app.routers.ml_gateway import allowed_document_ids, saring_rujukan
    from app.services.analysis_export_service import export_analysis
    from app.services.audit_service import EXPORT_ANALYSIS

    allowed_ids = allowed_document_ids(db, user=current_user)
    content_bytes, media_type, headers, basi, actual_mode = export_analysis(
        db=db,
        doc=doc,
        format_type=format,
        mode=mode,
        run_id=run_id,
        current_user=current_user,
        allowed_ids=allowed_ids,
        saring_rujukan_fn=saring_rujukan,
    )

    actor_user_id = getattr(current_user, "id", None) if current_user else None
    client_ip = request.client.host if request and request.client else None
    record_audit(
        db,
        action=EXPORT_ANALYSIS,
        user_id=actor_user_id,
        target_resource=f"document:{doc.id}",
        detail={
            "format": format,
            "mode": actual_mode,
            "run_id": run_id,
            "basi": basi,
        },
        ip_address=client_ip,
        commit=True,
    )

    catat_memori(f"ekspor analisa ({format}) dokumen #{document_id}")
    return Response(
        content=content_bytes,
        media_type=media_type,
        headers=headers,
    )

