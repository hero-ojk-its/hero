"""
Router: /api/v1/dashboard
Endpoint ringkasan statistik Knowledge Base dan pipeline ingest (Langkah 5).
Menggunakan query agregat SQL yang dioptimalkan tanpa N+1.
"""
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, case, desc, or_, and_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.document import Document
from app.models.ingest_failure import IngestFailure
from app.models.job_ingest import JobIngest
from app.models.scraping_source import ScrapingSource
from app.models.scan_session import ScanSession
from app.models.enums import (
    JenisSumber,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
    StatusTindakLanjut,
    StatusPindai,
)

from app.core.permissions import perlu_izin, Izin

router = APIRouter()


@router.get("/summary", summary="Ringkasan statistik Knowledge Base & Ingest")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    _user=Depends(perlu_izin(Izin.KB_BACA)),
) -> Dict[str, Any]:
    """
    Mengembalikan ringkasan statistik metrik Knowledge Base, status keberlakuan,
    pipeline ingest, dan sumber scraping dengan query agregat SQL yang efisien.
    """
    target_fase1 = 20

    # 1. Agregat Dokumen KB (Total corpus, draft, placed, inbox - hanya dokumen aktif)
    # Tambah inactive_documents untuk dokumen nonaktif.
    # Lampiran (is_attachment, mis. Abstrak/FAQ) bukan regulasi tersendiri: tidak dihitung pada jumlah
    # regulasi (corpus, draft, status, jenis, tahun) tetapi dihitung terpisah di attachment_docs (aktif).
    # placed/inbox (berkas fisik), inactive, dan duplicate_docs tetap menghitung semua baris dokumen.
    bukan_lampiran = Document.is_attachment == False  # noqa: E712
    doc_stats = (
        db.query(
            func.count(case((and_(Document.document_role == PeranDokumen.corpus_eksisting, Document.is_active == True, bukan_lampiran), 1))).label("corpus"),  # noqa: E712
            func.count(case((and_(Document.document_role == PeranDokumen.draft_kajian, Document.is_active == True, bukan_lampiran), 1))).label("draft"),  # noqa: E712
            func.count(case((and_(Document.is_attachment == True, Document.is_active == True), 1))).label("attachment"),  # noqa: E712
            func.count(case((and_(Document.file_path_pdf.like("kb/%"), Document.is_active == True), 1))).label("placed"),  # noqa: E712
            func.count(case((and_(~Document.file_path_pdf.like("kb/%"), Document.is_active == True), 1))).label("inbox"),  # noqa: E712
            func.count(case((Document.is_active == False, 1))).label("inactive"),  # noqa: E712
            func.count(case((and_(Document.is_active == False, Document.duplicate_of_id.isnot(None)), 1))).label("duplicate_docs"),  # noqa: E712
        )
        .one()
    )
    corpus_docs = doc_stats.corpus or 0
    draft_docs = doc_stats.draft or 0
    placed_docs = doc_stats.placed or 0
    inbox_docs = doc_stats.inbox or 0
    inactive_docs = doc_stats.inactive or 0
    duplicate_docs = doc_stats.duplicate_docs or 0
    attachment_docs = doc_stats.attachment or 0

    # 3. Status Keberlakuan (Hanya corpus eksisting aktif bukan lampiran, semua enum disertakan dengan default 0)
    # UAT 1.1: rincian ini harus berjumlah sama dengan corpus_documents. Draft kajian tidak punya
    # status keberlakuan yang bermakna, jadi tidak ikut dihitung. Nilai NULL/tak dikenal (kolomnya
    # NOT NULL, tetapi berjaga dari data lama) dimasukkan ke tidak_diketahui agar jumlahnya tetap pas.
    by_status_keberlakuan = {s.value: 0 for s in StatusKeberlakuan}
    status_keb_query = (
        db.query(Document.status_keberlakuan, func.count(Document.id))
        .filter(Document.document_role == PeranDokumen.corpus_eksisting, Document.is_active == True, bukan_lampiran)  # noqa: E712
        .group_by(Document.status_keberlakuan)
        .all()
    )
    for st, cnt in status_keb_query:
        key = st.value if hasattr(st, "value") else (str(st) if st is not None else None)
        if key not in by_status_keberlakuan:
            key = StatusKeberlakuan.tidak_diketahui.value
        by_status_keberlakuan[key] += cnt

    # 4. Status Pemrosesan (Hanya dokumen aktif bukan lampiran, semua enum disertakan dengan default 0)
    by_processing_status = {s.value: 0 for s in StatusPemrosesan}
    status_proc_query = (
        db.query(Document.processing_status, func.count(Document.id))
        .filter(Document.is_active == True, bukan_lampiran)  # noqa: E712
        .group_by(Document.processing_status)
        .all()
    )
    for st, cnt in status_proc_query:
        if st is not None:
            key = st.value if hasattr(st, "value") else str(st)
            by_processing_status[key] = cnt

    # 5. By Regulation Type (Hanya corpus eksisting aktif bukan lampiran, max 15)
    reg_type_query = (
        db.query(Document.regulation_type, func.count(Document.id).label("count"))
        .filter(Document.document_role == PeranDokumen.corpus_eksisting, Document.is_active == True, bukan_lampiran)  # noqa: E712
        .group_by(Document.regulation_type)
        .order_by(desc("count"), Document.regulation_type.nulls_last())
        .limit(15)
        .all()
    )
    by_regulation_type = []
    for rt, cnt in reg_type_query:
        if rt and str(rt).strip():
            by_regulation_type.append({"regulation_type": rt, "label": rt, "count": cnt})
        else:
            by_regulation_type.append({"regulation_type": None, "label": "Belum diketahui", "count": cnt})

    # 6. By Year (Hanya corpus eksisting aktif bukan lampiran): maks 15 tahun terbaru yang terisi, urut menurun,
    # lalu satu item "Belum diketahui" (year: null) di akhir bila ada, di luar batas 15.
    # Satu query (batas jumlah query dashboard): grup NULL diurutkan paling depan agar tidak
    # terpotong limit, disusul 15 tahun terbaru; item NULL dipindah ke akhir di Python.
    eff_year_expr = func.coalesce(Document.regulation_year, func.extract("year", Document.release_date))
    year_query = (
        db.query(eff_year_expr.label("year"), func.count(Document.id).label("count"))
        .filter(Document.document_role == PeranDokumen.corpus_eksisting, Document.is_active == True, bukan_lampiran)  # noqa: E712
        .group_by(eff_year_expr)
        .order_by(desc(eff_year_expr).nulls_first())
        .limit(16)
        .all()
    )
    by_year = [{"year": int(y), "label": str(int(y)), "count": cnt} for y, cnt in year_query if y is not None][:15]
    tanpa_tahun_cnt = next((cnt for y, cnt in year_query if y is None), 0)
    if tanpa_tahun_cnt > 0:
        by_year.append({"year": None, "label": "Belum diketahui", "count": tanpa_tahun_cnt})

    # 7. Ingest metrics: open failures, needs review, active scans
    open_failures_cnt = (
        db.query(func.count(IngestFailure.id))
        .filter(IngestFailure.follow_up_status == StatusTindakLanjut.belum_ditangani)
        .scalar()
        or 0
    )

    active_scans_cnt = (
        db.query(func.count(ScanSession.id))
        .filter(
            ScanSession.status.in_([
                StatusPindai.memindai,
                StatusPindai.siap_dipilih,
                StatusPindai.menarik,
            ])
        )
        .scalar()
        or 0
    )

    # Needs review count (hanya dokumen aktif)
    candidates = (
        db.query(Document.id, Document.processing_status, Document.extraction_confidence)
        .filter(
            Document.is_active == True,  # noqa: E712
            or_(
                Document.processing_status == StatusPemrosesan.perlu_koreksi,
                and_(
                    Document.processing_status == StatusPemrosesan.terindeks,
                    Document.metadata_corrected_at.is_(None),
                    Document.extraction_confidence.isnot(None),
                ),
            ),
        )
        .all()
    )
    needs_review_cnt = 0
    for cid, proc_st, conf in candidates:
        if proc_st == StatusPemrosesan.perlu_koreksi:
            needs_review_cnt += 1
        elif conf and isinstance(conf, dict):
            if any(isinstance(v, (int, float)) and v < settings.metadata_confidence_threshold for v in conf.values()):
                needs_review_cnt += 1

    # Recent jobs (5 terakhir)
    recent_job_objs = db.query(JobIngest).order_by(desc(JobIngest.id)).limit(5).all()
    recent_jobs = [
        {
            "id": j.id,
            "job_type": j.job_type.value if hasattr(j.job_type, "value") else str(j.job_type),
            "status": j.status.value if hasattr(j.status, "value") else str(j.status),
            "started_at": j.started_at.isoformat() if j.started_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
            "success_count": j.success_count,
            "duplicate_count": j.duplicate_count,
            "skipped_count": j.skipped_count or 0,
            "failed_count": j.failed_count,
            "processed_count": j.processed_count or 0,
            "total_found": j.total_found or 0,
        }
        for j in recent_job_objs
    ]

    # 8. Sources metrics
    by_source_type = {s.value: 0 for s in JenisSumber}
    total_sources = 0
    active_sources = 0
    sources_query = (
        db.query(
            ScrapingSource.source_type,
            func.count(ScrapingSource.id).label("cnt"),
            func.count(case((ScrapingSource.is_active == True, 1))).label("active_cnt"),  # noqa: E712
        )
        .group_by(ScrapingSource.source_type)
        .all()
    )
    for st, cnt, active_cnt in sources_query:
        if st is not None:
            key = st.value if hasattr(st, "value") else str(st)
            by_source_type[key] = cnt
            total_sources += cnt
            active_sources += (active_cnt or 0)

    return {
        "kb": {
            "corpus_documents": corpus_docs,
            "draft_documents": draft_docs,
            "inactive_documents": inactive_docs,
            "duplicate_documents": duplicate_docs,
            "attachment_docs": attachment_docs,
            "target_fase1": target_fase1,
            "target_met": corpus_docs >= target_fase1,
            "by_status_keberlakuan": by_status_keberlakuan,
            "by_processing_status": by_processing_status,
            "by_regulation_type": by_regulation_type,
            "by_year": by_year,
            "placed_documents": placed_docs,
            "inbox_documents": inbox_docs,
        },
        "ingest": {
            "open_failures": open_failures_cnt,
            "needs_review": needs_review_cnt,
            "active_scans": active_scans_cnt,
            "recent_jobs": recent_jobs,
        },
        "sources": {
            "total": total_sources,
            "active": active_sources,
            "by_type": by_source_type,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


from app.schemas.corong import CorongResponse


@router.get(
    "/corong",
    response_model=CorongResponse,
    responses={
        200: {
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/CorongResponse"}},
                "text/csv": {"schema": {"type": "string"}},
            },
            "description": "Statistik corong per sumber (JSON) atau berkas CSV ber-BOM",
        }
    },
    summary="Statistik corong per sumber (scan -> unduh -> simpan -> terbaca)",
)
def get_dashboard_corong(
    source_id: Optional[int] = Query(None, description="Filter untuk satu sumber spesifik"),
    format: str = Query("json", description="Format output: json | csv"),
    segar: bool = Query(False, description="Paksa hitung ulang tanpa cache"),
    db: Session = Depends(get_db),
    _user=Depends(perlu_izin(Izin.KB_BACA)),
):
    """
    [Langkah 27 / Langkah 32] Endpoint statistik corong per sumber: scan -> unduh -> simpan -> terbaca,
    dengan penanda PDF terproteksi, OCR vs teks langsung, dan drill-down kegagalan.
    Mendukung format JSON (dengan cache 60 detik) dan CSV (UTF-8 with BOM).
    """
    from app.services.corong_service import get_corong_data_cached, generate_corong_csv

    data = get_corong_data_cached(db, source_id=source_id, segar=segar)
    if format.lower() == "csv":
        csv_bytes, headers = generate_corong_csv(data)
        return Response(content=csv_bytes, media_type="text/csv; charset=utf-8", headers=headers)
    return data
