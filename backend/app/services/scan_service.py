"""
app/services/scan_service.py
Layanan utama untuk Alur Pindai Situs (Scan -> Bandingkan -> Centang -> Tarik).
Mengelola sesi pemindaian, perbandingan terhadap basis pengetahuan, pemilihan kandidat,
penarikan dokumen ke KB / ekspor folder ZIP, serta integrasi mode push.
"""
import hashlib
import io
import logging
import ssl
import time
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional, List, Tuple, Dict
from urllib.parse import urlsplit
from urllib.request import url2pathname

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text, func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, engine
from app.models.category import Category
from app.models.enums import (
    JenisSumber,
    StatusPindai,
    TujuanTarik,
    StatusKandidat,
    JenisJobIngest,
    StatusJobIngest,
    JenisKegagalan,
    KlasifikasiAkses,
    PeranDokumen,
)
from app.models.document import Document, tanpa_teks_besar
from app.models.job_ingest import JobIngest
from app.models.scraping_source import ScrapingSource
from app.models.scan_session import ScanSession
from app.models.scan_candidate import ScanCandidate
from app.models.ingest_failure import IngestFailure

from app.crawlers.base import BlockedUrlError, FetchTooLargeError, CrawlerError, FetchedFile
from app.crawlers.generic_html import SimpleHttpCrawler
from app.crawlers.registry import get_crawler
from app.core.memori import catat_memori
from app.services.column_fit import clip_to_columns
from app.crawlers.url_utils import (
    normalize_url,
    guard_url,
    parse_onedrive_filename_metadata,
    determine_doc_kind,
    extract_regulation_year,
    normalisasi_url_sumber,
    galat_untuk_log,
    url_untuk_log,
    URL_DAFTAR_REGULASI_OJK,
)
from app.services.folder_connector import list_pdf_files, FolderAccessError

# Peran dokumen yang bukan regulasi berdiri sendiri (lihat determine_doc_kind) — tidak
# boleh masuk KB sebagai dokumen sendiri lewat "Pilih Semua Baru".
NON_UTAMA_DOC_KINDS = {"abstrak", "faq", "lampiran", "non_regulasi"}
# doc_kind yang ditarik ke KB sebagai LAMPIRAN dokumen induk (bukan dokumen berdiri sendiri).
DOC_KIND_LAMPIRAN = {"abstrak", "faq", "lampiran"}


def centang_awal(doc_kind: Optional[str]) -> bool:
    """Pencentangan awal kandidat "baru" (Temuan UAT No 36): selaras dengan select_all_new.

    Abstrak/FAQ/Lampiran/non-regulasi tidak dicentang otomatis; tetap bisa dicentang manual (action='set').
    """
    return (doc_kind or "utama") not in NON_UTAMA_DOC_KINDS

from app.schemas.scan import (
    ScanCreate,
    ScanSelectionUpdate,
    ScanSelectionResponse,
    RejectedSelection,
    ScanSummaryCount,
    InternalCandidatesBatchIn,
)
from app.services.file_validation import sanitize_filename, sha256_berkas, validate_pdf, FileValidationError
from app.services.storage_service import get_storage_service
from app.services.ingest_service import IngestService, IngestItem, IngestOptions, DocumentMetadataInput, ItemOutcome
from app.services.naming_service import (
    build_standard_filename,
    NamingInput,
    validate_naming_format,
    validate_naming_separator,
)
from app.services.audit_service import (
    record_audit,
    START_SCAN,
    START_PULL,
    CANCEL_SCAN,
    DOWNLOAD_SCAN_EXPORT,
)

logger = logging.getLogger("hero.scan")

PEMBUKA_SCAN_NOL_KANDIDAT = "Pemindaian selesai tetapi tidak menemukan dokumen PDF."
# Saran untuk sumber situs web (teks #260, tidak berubah).
PESAN_SCAN_NOL_KANDIDAT = (
    f"{PEMBUKA_SCAN_NOL_KANDIDAT} Periksa alamat sumber "
    f"(untuk regulasi OJK gunakan {URL_DAFTAR_REGULASI_OJK}) atau naikkan kedalaman."
)
SARAN_NOL_ONEDRIVE = (
    "Tidak ditemukan PDF pada tautan OneDrive. Pastikan tautan dibagikan untuk 'Siapa pun yang memiliki tautan', "
    "dan bila PDF berada di subfolder, naikkan kedalaman pemindaian."
)


def kalimat_subfolder_tidak_ditelusuri(jumlah: int, kedalaman: Optional[int]) -> str:
    return f"Ada {jumlah} subfolder yang tidak ditelusuri karena kedalaman = {kedalaman}."


def nama_folder_relatif(path_folder: Optional[str]) -> str:
    """
    Nama folder sumber relatif terhadap akar LOCAL_SOURCE_ROOTS yang memuatnya (mis. `peraturan/internal`), agar path
    absolut server tidak tampil ke pengguna. Folder di luar akar / tidak terbaca -> nama folder terakhir saja.
    """
    if not path_folder:
        return "-"
    try:
        folder = Path(path_folder).resolve()
    except (OSError, ValueError):
        return Path(path_folder).name or "-"
    for akar in (r.strip() for r in (settings.local_source_roots or "").split(";")):
        if not akar:
            continue
        try:
            akar_res = Path(akar).resolve()
            rel = folder.relative_to(akar_res).as_posix()
        except (OSError, ValueError):
            continue
        return akar_res.name if rel in ("", ".") else rel
    return folder.name or "-"


def _ringkas_galat_crawler(errors: Optional[List[str]], blocked: bool) -> Optional[str]:
    """Alasan singkat dari hasil crawler (tanpa traceback) untuk pesan pengguna; detail lengkap tetap di `errors`."""
    if blocked:
        return "situs sumber memblokir akses otomatis (proteksi captcha/WAF terdeteksi)"
    for galat in errors or []:
        teks = " ".join(str(galat).split())
        if teks:
            return teks if len(teks) <= 200 else teks[:197] + "..."
    return None


def pesan_scan_nol_kandidat(
    catatan_url: Optional[str],
    url_tersimpan: Optional[str],
    url_pindai: Optional[str],
    errors: Optional[List[str]] = None,
    blocked: bool = False,
    *,
    jenis_sumber: Optional[JenisSumber] = None,
    jumlah_non_pdf: int = 0,
    subfolder_tidak_ditelusuri: int = 0,
    kedalaman: Optional[int] = None,
) -> str:
    """
    Pesan untuk scan yang selesai (siap_dipilih) dengan 0 kandidat; status tidak diubah.
    Pembuka sama untuk semua jenis sumber; sarannya per jenis:
    - situs web (bawaan): teks #260 (saran default.aspx OJK) + catatan normalisasi URL;
    - folder lokal: nama folder relatif terhadap akar (bukan path absolut) + jumlah berkas non-PDF yang diabaikan;
    - OneDrive: tautan "Siapa pun yang memiliki tautan" / kedalaman + jumlah subfolder yang tidak ditelusuri.
    """
    if jenis_sumber == JenisSumber.folder_lokal:
        pesan = (
            f"{PEMBUKA_SCAN_NOL_KANDIDAT} Folder '{nama_folder_relatif(url_tersimpan)}' tidak berisi berkas PDF. "
            "Tambahkan berkas PDF ke folder tersebut lalu pindai ulang."
        )
        if jumlah_non_pdf:
            pesan += f" Ada {jumlah_non_pdf} berkas non-PDF yang diabaikan."
    elif jenis_sumber == JenisSumber.onedrive_public:
        pesan = f"{PEMBUKA_SCAN_NOL_KANDIDAT} {SARAN_NOL_ONEDRIVE}"
    else:
        pesan = PESAN_SCAN_NOL_KANDIDAT
        if catatan_url:
            pesan += f" Catatan: {catatan_url} (alamat tersimpan: {url_tersimpan}; dipindai: {url_pindai})."
    if subfolder_tidak_ditelusuri:
        pesan += " " + kalimat_subfolder_tidak_ditelusuri(subfolder_tidak_ditelusuri, kedalaman)
    alasan = _ringkas_galat_crawler(errors, blocked)
    if alasan:
        pesan += f" Keterangan pemindai: {alasan}"
        if not pesan.endswith("."):
            pesan += "."
    return pesan


def pesan_gagal_pindai(exc: BaseException, url: Optional[str]) -> str:
    """
    Kalimat yang bisa dipahami pengguna untuk pemindaian yang gagal karena exception (status `gagal`).
    Detail teknis (traceback) cukup di log server.
    """
    host = (urlsplit(url).hostname if url else None) or "situs sumber"
    if isinstance(exc, BlockedUrlError):
        return f"Pemindaian gagal: alamat sumber tidak dapat diakses. {exc}"
    if isinstance(exc, CrawlerError):
        return f"Pemindaian gagal: {exc}"
    if isinstance(exc, httpx.TimeoutException):
        return f"Pemindaian gagal: {host} tidak merespons dalam batas waktu. Coba lagi beberapa saat lagi."
    if isinstance(exc, (httpx.HTTPError, ConnectionError, ssl.SSLError)):
        return (
            f"Pemindaian gagal: tidak dapat terhubung ke {host}. Periksa alamat sumber atau coba lagi nanti; "
            "bila berulang, situs mungkin menolak akses dari server HERO."
        )
    return (
        "Pemindaian gagal karena kesalahan tak terduga saat memproses hasil dari situs sumber. "
        "Detail teknis tercatat di log server."
    )


def get_scan_service(db: Session = None) -> "ScanService":
    """Factory helper untuk ScanService."""
    if db is None:
        db = SessionLocal()
    return ScanService(db)


class ScanService:
    def __init__(self, db: Session):
        self.db = db

    def start_scan(
        self,
        payload: ScanCreate,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> ScanSession:
        """
        [US-16, FR-SCR-02, FR-SCR-05] Memvalidasi dan menginisialisasi sesi pemindaian situs web baru.
        """
        # 1. Validasi keberadaan dan tipe sumber
        source = self.db.query(ScrapingSource).filter(ScrapingSource.id == payload.source_id).first()
        if not source:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sumber dokumen dengan ID {payload.source_id} tidak ditemukan.",
            )

        if not source.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Sumber nonaktif.",
            )

        if source.source_type not in (JenisSumber.situs_web, JenisSumber.onedrive_public, JenisSumber.folder_lokal):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Sumber bertipe '{source.source_type.value}' bukan merupakan situs_web, onedrive_public, atau folder_lokal.",
            )

        # 2. Cek apakah ada sesi pemindaian yang masih aktif untuk sumber ini
        active_session = (
            self.db.query(ScanSession)
            .filter(
                ScanSession.source_id == source.id,
                ScanSession.status.in_([
                    StatusPindai.antrian,
                    StatusPindai.memindai,
                    StatusPindai.menarik,
                ]),
            )
            .first()
        )
        if active_session:
            # Periksa batas waktu: jika sesi tidak ada aktivitas > scan_stuck_minutes (15 menit)
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.scan_stuck_minutes)
            last_active = active_session.updated_at or active_session.started_at or active_session.created_at
            if last_active and last_active < cutoff:
                logger.warning(
                    f"[Scan] Sesi aktif #{active_session.id} pada sumber '{source.name}' dianggap macet "
                    f"(terakhir aktif: {last_active}). Menandai sesi sebagai gagal."
                )
                active_session.status = StatusPindai.gagal
                active_session.error_message = f"Dihentikan karena server dimulai ulang. Batas waktu aktivitas terlampaui (> {settings.scan_stuck_minutes} menit)."
                active_session.finished_at = datetime.now(timezone.utc)
                if active_session.pull_job_id:
                    job = self.db.query(JobIngest).filter(JobIngest.id == active_session.pull_job_id).first()
                    if job and job.status in (StatusJobIngest.antrian, StatusJobIngest.berjalan):
                        job.status = StatusJobIngest.gagal
                        job.finished_at = datetime.now(timezone.utc)
                self.db.commit()
                active_session = None

        if active_session:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sumber '{source.name}' sedang dalam sesi pemindaian/penarikan aktif (scan_id={active_session.id}, status='{active_session.status.value}').",
            )

        # 3. Validasi kedalaman dan batas halaman
        if source.source_type == JenisSumber.folder_lokal:
            effective_depth = 1
        else:
            effective_depth = payload.crawl_depth or source.crawl_depth or 1
            if effective_depth < 1 or effective_depth > 5:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Kedalaman crawling (crawl_depth) harus berada dalam rentang 1-5.",
                )

        effective_max_pages = payload.max_pages or settings.crawl_max_pages
        if effective_max_pages < 1 or effective_max_pages > settings.crawl_max_pages:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Batas halaman (max_pages) harus berada dalam rentang 1-{settings.crawl_max_pages}.",
            )

        # 3b. URL yang dipakai pemindaian (situs web): akhiran `/*` dibuang dan halaman regulasi OJK diarahkan
        # ke default.aspx, agar sumber yang SUDAH tersimpan dengan `/id/regulasi/` ikut benar. URL sumber di DB
        # tidak diubah; catatan disimpan di stats sesi dan pesan sumber.
        url_pindai, catatan_url = source.url, None
        if source.source_type == JenisSumber.situs_web:
            url_pindai, catatan_url = normalisasi_url_sumber(source.url)
            if catatan_url:
                logger.info(
                    f"[Scan] URL sumber #{source.id} ({url_untuk_log(source.url)}) dipindai sebagai "
                    f"{url_untuk_log(url_pindai)}: {catatan_url}."
                )

        # 4. Perlindungan SSRF sebelum sesi dibuat (hanya untuk URL situs web/OneDrive)
        if source.source_type in (JenisSumber.situs_web, JenisSumber.onedrive_public):
            try:
                guard_url(url_pindai, allow_private=settings.crawl_allow_private_networks)
            except BlockedUrlError as bue:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"URL sumber tidak lolos pemeriksaan keamanan SSRF: {bue}",
                )

        # 5. Buat entri ScanSession baru
        stats_awal = {"max_pages": effective_max_pages}
        if catatan_url:
            stats_awal["catatan_url"] = catatan_url
        mode_sesi = mode_pindai(settings.crawler_backend, source, url_pindai,
                                payload.crawler_adapter or source.crawler_adapter)
        session = ScanSession(
            source_id=source.id,
            start_url=url_pindai,
            crawl_depth=effective_depth,
            mode=mode_sesi,
            crawler_adapter=payload.crawler_adapter or source.crawler_adapter,
            status=StatusPindai.antrian,
            requested_by_user_id=actor_user_id,
            errors=[],
            blocked=False,
            stats=stats_awal,
        )
        self.db.add(session)
        self.db.flush()

        # Update last_run status pada ScrapingSource
        source.last_run_status = "berjalan"
        source.last_run_message = f"Memulai sesi pemindaian #{session.id} (depth={effective_depth})."
        if catatan_url:
            source.last_run_message += f" {catatan_url}: {url_pindai}."

        # Catat Audit Log
        record_audit(
            self.db,
            action=START_SCAN,
            user_id=actor_user_id,
            target_resource=f"scan:{session.id}",
            detail={
                "source_id": source.id,
                "start_url": source.url,
                "crawl_depth": effective_depth,
                "max_pages": effective_max_pages,
            },
            ip_address=ip_address,
            commit=False,
        )

        self.db.commit()
        self.db.refresh(session)
        return session

    def execute_scan(self, scan_id: int) -> None:
        """
        Menjalankan pemindaian URL situs secara asynchronous di background worker.
        Menggunakan database session tersendiri dan advisory lock pada koneksi khusus (engine.connect()).
        """
        lock_conn = None
        lock_acquired = False
        lock_key = None
        lock_ns = 1396924750

        with SessionLocal() as db:
            session = db.query(ScanSession).filter(ScanSession.id == scan_id).first()
            if not session:
                logger.error(f"[Scan] Sesi pemindaian ID {scan_id} tidak ditemukan.")
                return

            source = db.query(ScrapingSource).filter(ScrapingSource.id == session.source_id).first() if session.source_id else None
            lock_key = session.source_id or scan_id
            # Dibaca sebelum try: setelah rollback di blok except atribut ORM tidak boleh disentuh dulu,
            # dan `stats` ditimpa hasil crawler di langkah 7.
            url_pindai = session.start_url
            catatan_url = (session.stats or {}).get("catatan_url")

            # Seluruh badan proses pemindaian termasuk perolehan kunci berada di dalam try/finally
            try:
                # 1. Dapatkan advisory lock berbasis source_id untuk mencegah race condition pada koneksi khusus
                try:
                    lock_conn = engine.connect()
                    res = lock_conn.execute(
                        text("SELECT pg_try_advisory_lock(:ns, :key)"),
                        {"ns": lock_ns, "key": lock_key},
                    ).scalar()
                    lock_acquired = bool(res)
                except Exception as e:
                    logger.warning(f"[Scan] Gagal memanggil pg_try_advisory_lock: {e}")
                    lock_acquired = True

                if not lock_acquired:
                    session.status = StatusPindai.gagal
                    session.error_message = "Pemindaian sumber ini sedang diproses oleh eksekusi lain."
                    session.finished_at = datetime.now(timezone.utc)
                    if source:
                        source.last_run_status = "gagal"
                        source.last_run_message = session.error_message
                    db.commit()
                    return

                # 2. Perbarui status menjadi memindai
                session.status = StatusPindai.memindai
                session.started_at = datetime.now(timezone.utc)
                session.updated_at = datetime.now(timezone.utc)
                db.commit()

                # Jika mode push, biarkan status memindai menunggu push API
                if session.mode == "push":
                    return

                # 3a. Penanganan khusus sumber folder_lokal
                if source and source.source_type == JenisSumber.folder_lokal:
                    session.crawler_name = "local_folder"
                    try:
                        statistik_folder: Dict[str, int] = {}
                        folder_entries = list_pdf_files(
                            Path(source.url),
                            recursive=source.recursive,
                            max_files=settings.local_source_max_files_per_run,
                            statistik=statistik_folder,
                        )
                    except FolderAccessError as fae:
                        session.status = StatusPindai.gagal
                        session.error_message = str(fae)
                        session.finished_at = datetime.now(timezone.utc)
                        if source:
                            source.last_run_status = "gagal"
                            source.last_run_message = str(fae)
                        db.commit()
                        return

                    c_total = len(folder_entries)
                    c_new = 0
                    c_exist = 0
                    c_uncert = 0

                    for entry in folder_entries:
                        try:
                            f_hash = sha256_berkas(entry.absolute_path)
                        except Exception as e:
                            logger.warning(f"Gagal membaca file {entry.absolute_path}: {e}")
                            continue

                        f_url = entry.absolute_path.as_uri()
                        u_hash = hashlib.sha256(f_url.encode("utf-8")).hexdigest()

                        meta = parse_onedrive_filename_metadata(entry.absolute_path.name)
                        # Langkah 12e: Jangan mengarang tanggal 1 Januari untuk folder lokal
                        rel_d = None

                        # Cocokkan terhadap KB:
                        # 1. hash + size sama -> sudah_ada
                        matched_doc = (
                            db.query(Document)
                            .filter(
                                Document.file_hash == f_hash,
                                Document.file_size_bytes == entry.size_bytes,
                            )
                            .first()
                        )

                        if matched_doc:
                            m_status = StatusKandidat.sudah_ada
                            m_reason = "hash_dan_ukuran_sama"
                            m_doc_id = matched_doc.id
                            is_selected = False
                            c_exist += 1
                        else:
                            # 2. Periksa nama (clean) & ukuran sama -> mungkin_ada
                            clean_fname = sanitize_filename(entry.absolute_path.name).lower()
                            size_matches = (
                                db.query(Document)
                                .filter(Document.file_size_bytes == entry.size_bytes)
                                .all()
                            )
                            fuzzy_doc = None
                            for d in size_matches:
                                orig_c = sanitize_filename(d.original_filename or "").lower()
                                std_c = sanitize_filename(d.standardized_filename or "").lower()
                                if clean_fname and (clean_fname == orig_c or clean_fname == std_c):
                                    fuzzy_doc = d
                                    break

                            if fuzzy_doc:
                                m_status = StatusKandidat.mungkin_ada
                                m_reason = "nama_dan_ukuran_sama"
                                m_doc_id = fuzzy_doc.id
                                is_selected = False
                                c_uncert += 1
                            else:
                                m_status = StatusKandidat.baru
                                m_reason = None
                                m_doc_id = None
                                is_selected = centang_awal(determine_doc_kind(entry.absolute_path.name))
                                c_new += 1

                        cand_reg_year = meta.get("regulation_year") or meta.get("release_year") or extract_regulation_year(
                            regulation_number=meta.get("regulation_number"),
                            title=entry.absolute_path.stem.replace("_", " "),
                            filename=entry.absolute_path.name,
                            release_date=None,
                        )
                        cand_row = ScanCandidate(
                            scan_id=session.id,
                            url=f_url,
                            url_hash=u_hash,
                            filename=entry.absolute_path.name,
                            size_bytes=entry.size_bytes,
                            found_on_page=f"folder://{source.id}",
                            depth=1,
                            document_title=entry.absolute_path.stem.replace("_", " "),
                            detail_url=None,
                            final_url=f_url,
                            doc_kind=determine_doc_kind(entry.absolute_path.name) or "utama",
                            regulation_number=meta.get("regulation_number"),
                            regulation_type=meta.get("regulation_type"),
                            release_date=rel_d,
                            regulation_year=cand_reg_year,
                            size_source="local",
                            source_path=entry.relative_path,
                            match_status=m_status,
                            match_reason=m_reason,
                            match_document_id=m_doc_id,
                            selected=is_selected,
                        )
                        db.add(cand_row)

                    session.candidates_total = c_total
                    session.candidates_new = c_new
                    session.candidates_existing = c_exist
                    session.candidates_uncertain = c_uncert
                    session.pages_visited = 1
                    session.truncated = False
                    session.errors = []
                    session.blocked = False
                    session.stats = {"total_found": c_total}
                    session.scanned_at = datetime.now(timezone.utc)
                    session.status = StatusPindai.siap_dipilih

                    # 0 PDF: status tetap siap_dipilih; pesan di error_message sesi + last_run_message sumber
                    # (aturan sama dengan cabang 3b). Path absolut server tidak ditampilkan.
                    pesan_nol_folder = None
                    if c_total == 0:
                        pesan_nol_folder = pesan_scan_nol_kandidat(
                            None,
                            source.url,
                            source.url,
                            jenis_sumber=JenisSumber.folder_lokal,
                            jumlah_non_pdf=statistik_folder.get("non_pdf", 0),
                        )
                        session.error_message = pesan_nol_folder
                        logger.warning(f"[Scan] Sesi #{session.id}: folder lokal sumber #{source.id} tanpa PDF.")

                    if source:
                        source.last_run_at = datetime.now(timezone.utc)
                        source.last_run_status = "selesai"
                        source.last_run_message = pesan_nol_folder or (
                            f"Dipindai folder lokal: {c_total} PDF "
                            f"(baru {c_new}, sudah ada {c_exist}, mungkin ada {c_uncert})."
                        )
                    db.commit()
                    return

                # 3b. Dapatkan crawler aktif untuk situs web / onedrive
                try:
                    crawler = get_crawler(
                        settings,
                        source_url=session.start_url,
                        crawler_adapter=session.crawler_adapter or (source.crawler_adapter if source else None),
                    )
                except TypeError:
                    crawler = get_crawler(settings)
                if not crawler:
                    session.status = StatusPindai.gagal
                    session.error_message = "Tidak ada crawler aktif yang terkonfigurasi pada sistem."
                    session.finished_at = datetime.now(timezone.utc)
                    if source:
                        source.last_run_status = "gagal"
                        source.last_run_message = session.error_message
                    db.commit()
                    return

                session.crawler_name = crawler.name

                def progress_cb(pages: int, cand_count: int):
                    """Callback progres pemindaian."""
                    session.pages_visited = pages
                    session.candidates_total = cand_count
                    try:
                        db.commit()
                    except Exception:
                        pass

                def cancel_cb() -> bool:
                    """Pemeriksaan apakah pengguna meminta pembatalan."""
                    db.refresh(session)
                    return bool(session.cancel_requested)

                # 4. Eksekusi pemindaian situs
                scan_max_pages = (session.stats or {}).get("max_pages") or settings.crawl_max_pages
                scan_res = crawler.scan(
                    session.start_url,
                    session.crawl_depth,
                    max_pages=scan_max_pages,
                    max_candidates=settings.crawl_max_candidates,
                    progress=progress_cb,
                    should_cancel=cancel_cb,
                )

                db.refresh(session)
                if session.cancel_requested:
                    session.status = StatusPindai.dibatalkan
                    session.finished_at = datetime.now(timezone.utc)
                    if source:
                        source.last_run_status = "gagal"
                        source.last_run_message = f"Pemindaian #{session.id} dibatalkan oleh pengguna."
                    db.commit()
                    return

                # 5. Simpan kandidat PDF ke database
                # (PDF yang sama bisa tertaut dari beberapa regulasi dalam satu scan; unique
                # constraint (scan_id, url_hash) menolak duplikat, jadi simpan sekali saja.)
                seen_hashes: set = set()
                for cand in scan_res.candidates:
                    norm_url = normalize_url(cand.url)
                    url_hash = hashlib.sha256(norm_url.encode("utf-8")).hexdigest()
                    if url_hash in seen_hashes:
                        continue
                    seen_hashes.add(url_hash)
                    cand_reg_year = getattr(cand, "regulation_year", None) or extract_regulation_year(
                        regulation_number=cand.regulation_number,
                        title=cand.document_title,
                        filename=cand.filename,
                        release_date=cand.release_date,
                    )
                    candidate_row = ScanCandidate(
                        scan_id=session.id,
                        url=norm_url,
                        url_hash=url_hash,
                        filename=cand.filename,
                        size_bytes=cand.size_bytes,
                        found_on_page=cand.found_on_page,
                        depth=cand.depth,
                        document_title=cand.document_title,
                        detail_url=cand.detail_url,
                        final_url=cand.final_url,
                        doc_kind=cand.doc_kind or "utama",
                        regulation_number=cand.regulation_number,
                        regulation_type=cand.regulation_type,
                        bidang=cand.bidang,
                        sub_bidang=cand.sub_bidang,
                        release_date=cand.release_date,
                        effective_date=cand.effective_date,
                        regulation_year=cand_reg_year,
                        match_warning=cand.match_warning,
                        status_keberlakuan=cand.status_keberlakuan or "tidak_diketahui",
                        size_source=cand.size_source or "unknown",
                        source_path=cand.source_path,
                    )
                    # Nilai dari situs sumber bisa lebih panjang dari kolom (mis. daftar
                    # "Sub Sektor"); tanpa dipangkas, INSERT gagal dan seluruh sesi macet.
                    clip_to_columns(candidate_row)
                    db.add(candidate_row)

                logger.info(f"[Scan] Sesi #{session.id}: crawling selesai, menyimpan {len(scan_res.candidates)} kandidat.")
                db.flush()

                # 6. Jalankan perbandingan terhadap Knowledge Base (§3.4)
                logger.info(f"[Scan] Sesi #{session.id}: kandidat tersimpan, membandingkan dengan Knowledge Base.")
                self._compare_candidates_with_kb(session, db)

                # 7. Selesaikan pemindaian dan ubah status ke siap_dipilih
                session.pages_visited = scan_res.pages_visited
                session.truncated = scan_res.truncated
                session.errors = scan_res.errors
                session.blocked = scan_res.blocked
                session.stats = {**(scan_res.stats or {}), "catatan_url": catatan_url} if catatan_url else scan_res.stats
                session.scanned_at = datetime.now(timezone.utc)
                session.status = StatusPindai.siap_dipilih

                # 0 kandidat: status tetap siap_dipilih (tanpa nilai enum baru), tetapi pengguna diberi tahu
                # lewat error_message sesi (ditampilkan halaman pindai) dan last_run_message sumber.
                jenis_sumber = source.source_type if source else None
                if crawler.name == "onedrive_share":
                    jenis_sumber = JenisSumber.onedrive_public
                subfolder_terlewat = int((scan_res.stats or {}).get("subfolder_tidak_ditelusuri") or 0)
                kedalaman_pindai = (scan_res.stats or {}).get("kedalaman_maks") or session.crawl_depth

                pesan_nol = None
                if not session.candidates_total:
                    pesan_nol = pesan_scan_nol_kandidat(
                        catatan_url,
                        source.url if source else None,
                        url_pindai,
                        scan_res.errors,
                        scan_res.blocked,
                        jenis_sumber=jenis_sumber,
                        subfolder_tidak_ditelusuri=subfolder_terlewat,
                        kedalaman=kedalaman_pindai,
                    )
                    session.error_message = pesan_nol
                    logger.warning(
                        f"[Scan] Sesi #{session.id}: 0 kandidat dari {url_untuk_log(url_pindai)}; "
                        f"errors={[galat_untuk_log(g) for g in scan_res.errors or []]}"
                    )

                if source:
                    source.last_run_at = datetime.now(timezone.utc)
                    source.last_run_status = "selesai"
                    source.last_run_message = pesan_nol or (
                        f"Dipindai: {session.pages_visited} halaman, {session.candidates_total} PDF "
                        f"(baru {session.candidates_new}, sudah ada {session.candidates_existing}, "
                        f"mungkin ada {session.candidates_uncertain})."
                    )
                    # Kandidat > 0 tetapi ada subfolder yang tidak ditelusuri: cukup di last_run_message
                    # (error_message tetap kosong agar tidak tampil sebagai kotak galat).
                    if not pesan_nol and subfolder_terlewat:
                        source.last_run_message += " " + kalimat_subfolder_tidak_ditelusuri(
                            subfolder_terlewat, kedalaman_pindai
                        )

                db.commit()
                logger.info(f"[Scan] Sesi #{session.id} selesai dipindai: {session.candidates_total} kandidat ditemukan.")

            except Exception as exc:
                # Jangan menyentuh atribut ORM (mis. session.id) sebelum rollback: pada sesi
                # yang "menunggu rollback" itu sendiri melempar PendingRollbackError.
                logger.exception(f"[Scan] Kesalahan tak terduga saat pemindaian sesi #{scan_id}: {exc}")
                # Setelah flush/INSERT gagal, sesi SQLAlchemy "menunggu rollback": commit
                # langsung akan melempar PendingRollbackError sehingga status gagal tidak
                # pernah tersimpan dan sesi menggantung di 'memindai' selamanya.
                try:
                    db.rollback()
                    pesan_gagal = pesan_gagal_pindai(exc, url_pindai)
                    session.status = StatusPindai.gagal
                    session.error_message = pesan_gagal[:1000]
                    session.finished_at = datetime.now(timezone.utc)
                    if source:
                        source.last_run_status = "gagal"
                        source.last_run_message = pesan_gagal[:500]
                    db.commit()
                except Exception as exc2:  # noqa: BLE001
                    logger.exception(f"[Scan] Gagal mencatat kegagalan sesi #{scan_id}: {exc2}")
                    db.rollback()

            finally:
                catat_memori(f"sesi scan #{scan_id}")
                if lock_conn is not None:
                    try:
                        if lock_acquired and lock_key is not None:
                            try:
                                unlocked = lock_conn.execute(
                                    text("SELECT pg_advisory_unlock(:ns, :key)"),
                                    {"ns": lock_ns, "key": lock_key},
                                ).scalar()
                                if not unlocked:
                                    logger.warning(
                                        f"[Scan] pg_advisory_unlock({lock_ns}, {lock_key}) mengembalikan False."
                                    )
                            except Exception as e:
                                logger.warning(f"[Scan] Gagal memanggil pg_advisory_unlock: {e}")
                    finally:
                        try:
                            lock_conn.close()
                        except Exception as e:
                            logger.warning(f"[Scan] Gagal menutup lock_conn: {e}")

    def _compare_candidates_with_kb(self, session: ScanSession, db: Session) -> None:
        """
        [US-16, FR-SCR-02] Membandingkan kandidat PDF dengan Knowledge Base menggunakan batch query.
        Aturan:
        1. URL sama persis (setelah normalisasi) -> sudah_ada (url_sama), selected=False (dilarang dicentang).
        2. Nama file (sanitize) sama & ukuran byte sama persis -> mungkin_ada (nama_dan_ukuran_sama), selected=False (boleh dicentang).
        3. Selain itu -> baru, selected=True kecuali doc_kind abstrak/faq/lampiran/non_regulasi (centang_awal).
        """
        candidates = db.query(ScanCandidate).filter(ScanCandidate.scan_id == session.id).all()
        if not candidates:
            session.candidates_total = 0
            session.candidates_new = 0
            session.candidates_existing = 0
            session.candidates_uncertain = 0
            return

        # 1. Batch query 1: Ambil dokumen berdasarkan URL
        urls = [c.url for c in candidates]
        matching_url_docs = db.query(Document).options(*tanpa_teks_besar()).filter(Document.source_url.in_(urls)).all()
        url_doc_map = {normalize_url(d.source_url): d for d in matching_url_docs if d.source_url}

        # 2. Batch query 2: Ambil dokumen berdasarkan ukuran file
        sizes = [c.size_bytes for c in candidates if c.size_bytes is not None]
        size_doc_map: Dict[int, List[Tuple[str, str, Document]]] = {}
        if sizes:
            matching_size_docs = db.query(Document).options(*tanpa_teks_besar()).filter(Document.file_size_bytes.in_(sizes)).all()
            for d in matching_size_docs:
                if d.file_size_bytes:
                    orig_clean = sanitize_filename(d.original_filename or "").lower()
                    std_clean = sanitize_filename(d.standardized_filename or "").lower()
                    size_doc_map.setdefault(d.file_size_bytes, []).append((orig_clean, std_clean, d))

        c_total = len(candidates)
        c_new = 0
        c_exist = 0
        c_uncert = 0

        for cand in candidates:
            # Pengecekan 1: URL sama
            norm_cand_url = normalize_url(cand.url)
            matched_by_url = url_doc_map.get(norm_cand_url)
            if matched_by_url:
                cand.match_status = StatusKandidat.sudah_ada
                cand.match_reason = "url_sama"
                cand.match_document_id = matched_by_url.id
                cand.selected = False
                c_exist += 1
                continue

            # Pengecekan 2: Nama dan ukuran sama
            if cand.size_bytes is not None and cand.size_bytes in size_doc_map:
                cand_clean_name = sanitize_filename(cand.filename).lower()
                matched_by_size_name = None
                for orig_n, std_n, doc in size_doc_map[cand.size_bytes]:
                    if cand_clean_name and (cand_clean_name == orig_n or cand_clean_name == std_n):
                        matched_by_size_name = doc
                        break

                if matched_by_size_name:
                    cand.match_status = StatusKandidat.mungkin_ada
                    cand.match_reason = "nama_dan_ukuran_sama"
                    cand.match_document_id = matched_by_size_name.id
                    cand.selected = False
                    c_uncert += 1
                    continue

            # Pengecekan 3: Baru
            cand.match_status = StatusKandidat.baru
            cand.match_reason = None
            cand.match_document_id = None
            cand.selected = centang_awal(cand.doc_kind)
            c_new += 1

        session.candidates_total = c_total
        session.candidates_new = c_new
        session.candidates_existing = c_exist
        session.candidates_uncertain = c_uncert

    def update_selection(self, scan_id: int, payload: ScanSelectionUpdate) -> ScanSelectionResponse:
        """
        [US-16] Memperbarui pilihan centang kandidat PDF pada status siap_dipilih.
        """
        session = self.db.query(ScanSession).filter(ScanSession.id == scan_id).first()
        if not session:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sesi pemindaian dengan ID {scan_id} tidak ditemukan.",
            )

        if session.status not in (StatusPindai.siap_dipilih, StatusPindai.selesai):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Pilihan kandidat hanya dapat diubah saat status sesi 'siap_dipilih' atau 'selesai' (status saat ini: '{session.status.value}').",
            )

        candidates = self.db.query(ScanCandidate).filter(ScanCandidate.scan_id == scan_id).all()
        cand_map = {c.id: c for c in candidates}
        rejected: List[RejectedSelection] = []

        if payload.action == "select_all_new":
            # "Baru" berarti belum ada di KB DAN bukan Abstrak/FAQ/Lampiran/non-regulasi —
            # keempatnya bukan dokumen regulasi berdiri sendiri (ditemukan di produksi:
            # "Pilih Semua Baru" menarik 35 abstrak/faq ke KB karena hanya menyaring
            # match_status, bukan doc_kind). Tetap bisa dipilih manual lewat action='set'
            # bagi kasus yang memang perlu, misalnya audit Lampiran yang belum tertaut.
            # UAT 1.8: hanya match_status 'baru'. 'mungkin_ada' (nama & ukuran sama dengan dokumen KB)
            # tidak ikut, selaras dengan pencentangan awal di _compare_candidates_with_kb; pengguna
            # tetap bisa mencentangnya manual lewat action='set'.
            for c in candidates:
                kind = c.doc_kind or "utama"
                if c.match_status == StatusKandidat.baru and kind not in NON_UTAMA_DOC_KINDS:
                    c.selected = True
                else:
                    c.selected = False

        elif payload.action == "select_none":
            for c in candidates:
                c.selected = False

        elif payload.action == "set":
            if payload.candidate_ids is None or payload.selected is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Field 'candidate_ids' dan 'selected' wajib diisi jika action='set'.",
                )

            for cid in payload.candidate_ids:
                cand = cand_map.get(cid)
                if not cand:
                    continue
                # Kandidat 'sudah_ada' dilarang dicentang
                if cand.match_status == StatusKandidat.sudah_ada and payload.selected:
                    rejected.append(
                        RejectedSelection(
                            id=cid,
                            reason="Kandidat sudah ada di basis pengetahuan dan tidak dapat dipilih untuk ditarik.",
                        )
                    )
                else:
                    cand.selected = bool(payload.selected)

        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Aksi pemilihan '{payload.action}' tidak valid. Gunakan: 'select_all_new', 'select_none', atau 'set'.",
            )

        self.db.commit()

        # Hitung ringkasan terbaru
        terpilih_count = sum(1 for c in candidates if c.selected)
        summary = ScanSummaryCount(
            total=session.candidates_total,
            baru=session.candidates_new,
            sudah_ada=session.candidates_existing,
            mungkin_ada=session.candidates_uncertain,
            terpilih=terpilih_count,
        )

        return ScanSelectionResponse(
            scan_id=scan_id,
            summary=summary,
            rejected_ids=rejected,
        )

    def start_pull(
        self,
        scan_id: int,
        destination: TujuanTarik,
        naming_format: Optional[List[str]] = None,
        naming_separator: Optional[str] = None,
        category_id: Optional[int] = None,
        actor_user_id: Optional[int] = None,
        actor_username: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Tuple[ScanSession, JobIngest]:
        """
        [US-16, FR-SCR-05] Memulai proses penarikan kandidat PDF terpilih ke tujuan yang ditentukan.
        """
        session = self.db.query(ScanSession).filter(ScanSession.id == scan_id).first()
        if not session:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sesi pemindaian dengan ID {scan_id} tidak ditemukan.",
            )

        if session.status not in (StatusPindai.siap_dipilih, StatusPindai.selesai):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Penarikan hanya dapat dimulai dari status 'siap_dipilih' atau 'selesai' (status saat ini: '{session.status.value}').",
            )

        source = self.db.query(ScrapingSource).filter(ScrapingSource.id == session.source_id).first() if session.source_id else None

        # Tolak tujuan 'unduh_folder' untuk sumber folder lokal (Butir 2)
        if source and source.source_type == JenisSumber.folder_lokal and destination == TujuanTarik.unduh_folder:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Tujuan 'unduh_folder' tidak didukung untuk sumber folder lokal. Berkas folder lokal sudah berada di penyimpanan lokal.",
            )

        # Validasi kategori jika diberikan (Butir 4)
        if category_id is not None:
            cat = self.db.query(Category).filter(Category.id == category_id).first()
            if not cat:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Kategori dengan ID {category_id} tidak ditemukan.",
                )

        selected_count = (
            self.db.query(ScanCandidate)
            .filter(ScanCandidate.scan_id == scan_id, ScanCandidate.selected == True)
            .count()
        )
        if selected_count < 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Tidak ada kandidat PDF yang dipilih untuk ditarik. Silakan pilih minimal 1 berkas.",
            )

        eff_format = naming_format
        eff_separator = naming_separator
        if eff_format is None and source and source.default_naming_format:
            eff_format = source.default_naming_format
            if eff_separator is None:
                eff_separator = source.default_naming_separator

        if eff_format:
            validate_naming_format(eff_format)
        if eff_separator:
            validate_naming_separator(eff_separator)

        ingest_opts = {}
        if eff_format is not None:
            ingest_opts["naming_format"] = eff_format
        if eff_separator is not None:
            ingest_opts["naming_separator"] = eff_separator

        # Buat JobIngest untuk penarikan
        trigger_name = actor_username or "manual_scan_pull"
        pull_job_type = JenisJobIngest.sinkron_folder if (source and source.source_type == JenisSumber.folder_lokal) else JenisJobIngest.scraping
        job = JobIngest(
            job_type=pull_job_type,
            source_id=session.source_id,
            category_id=category_id,
            status=StatusJobIngest.antrian,
            total_found=selected_count,
            processed_count=0,
            skipped_count=0,
            success_count=0,
            duplicate_count=0,
            failed_count=0,
            source_ref=f"scan:{session.id}",
            triggered_by=trigger_name[:100],
        )
        self.db.add(job)
        self.db.flush()

        session.status = StatusPindai.menarik
        session.destination = destination
        session.pull_job_id = job.id
        session.category_id = category_id
        session.naming_format = eff_format
        session.naming_separator = eff_separator

        # Catat Audit Log
        record_audit(
            self.db,
            action=START_PULL,
            user_id=actor_user_id,
            target_resource=f"scan:{session.id}",
            detail={
                "scan_id": session.id,
                "job_id": job.id,
                "destination": destination.value,
                "selected_count": selected_count,
                "naming_format": eff_format,
                "naming_separator": eff_separator,
            },
            ip_address=ip_address,
            commit=False,
        )

        self.db.commit()
        self.db.refresh(session)
        self.db.refresh(job)
        return session, job

    def execute_pull(self, scan_id: int) -> None:
        """
        Mengeksekusi penarikan berkas PDF terpilih di background worker.
        Menggunakan database session tersendiri dan advisory lock pada koneksi khusus (engine.connect()).
        """
        lock_conn = None
        lock_acquired = False
        lock_key = None
        lock_ns = 1396924751

        with SessionLocal() as db:
            session = db.query(ScanSession).filter(ScanSession.id == scan_id).first()
            if not session or not session.pull_job_id:
                logger.error(f"[Pull] Sesi #{scan_id} atau pull_job_id tidak valid.")
                return

            job = db.query(JobIngest).filter(JobIngest.id == session.pull_job_id).first()
            source = db.query(ScrapingSource).filter(ScrapingSource.id == session.source_id).first() if session.source_id else None
            lock_key = session.source_id or scan_id

            # Seluruh badan proses penarikan termasuk perolehan kunci berada di dalam try/finally
            try:
                # Dapatkan advisory lock khusus penarikan (magic: 1396924751) dengan toleransi retry pada koneksi khusus
                try:
                    lock_conn = engine.connect()
                    for _ in range(5):
                        try:
                            res = lock_conn.execute(
                                text("SELECT pg_try_advisory_lock(:ns, :key)"),
                                {"ns": lock_ns, "key": lock_key},
                            ).scalar()
                            lock_acquired = bool(res)
                            if lock_acquired:
                                break
                        except Exception as e:
                            logger.warning(f"[Pull] Gagal memanggil pg_try_advisory_lock: {e}")
                            lock_acquired = True
                            break
                        time.sleep(0.5)
                except Exception as e:
                    logger.warning(f"[Pull] Gagal membuka koneksi dedicated lock: {e}")
                    lock_acquired = True

                if not lock_acquired:
                    session.status = StatusPindai.gagal
                    session.error_message = "Proses penarikan sedang diproses oleh eksekusi lain."
                    session.finished_at = datetime.now(timezone.utc)
                    if job:
                        job.status = StatusJobIngest.gagal
                        job.finished_at = datetime.now(timezone.utc)
                    db.commit()
                    return

                job.status = StatusJobIngest.berjalan
                job.started_at = datetime.now(timezone.utc)
                session.updated_at = datetime.now(timezone.utc)
                db.commit()

                # Gunakan crawler untuk mengunduh berkas
                try:
                    crawler = (
                        get_crawler(
                            settings,
                            source_url=session.start_url,
                            crawler_adapter=session.crawler_adapter or (source.crawler_adapter if source else None),
                        )
                        or SimpleHttpCrawler(allow_private=settings.crawl_allow_private_networks)
                    )
                except TypeError:
                    crawler = get_crawler(settings) or SimpleHttpCrawler(allow_private=settings.crawl_allow_private_networks)
                storage = get_storage_service()
                ingest_svc = IngestService(db, storage, max_upload_bytes=settings.max_fetch_bytes)

                candidates = (
                    db.query(ScanCandidate)
                    .filter(ScanCandidate.scan_id == session.id, ScanCandidate.selected == True)
                    .order_by(ScanCandidate.id.asc())
                    .all()
                )

                for cand in candidates:
                    # Cek pembatalan antar berkas
                    db.refresh(session)
                    if session.cancel_requested:
                        break

                    # 1. Unduh atau baca berkas. Lepas dulu isi berkas sebelumnya: `item`/`f_bytes` memegangnya,
                    # sehingga tanpa ini dua berkas besar berada di memori sekaligus.
                    fetched = item = f_bytes = None
                    if (source and source.source_type == JenisSumber.folder_lokal) or cand.size_source == "local":
                        try:
                            local_path = None
                            if cand.url.startswith("file://"):
                                p_clean = urlsplit(cand.url).path
                                local_path = Path(url2pathname(p_clean))
                            elif source and cand.source_path:
                                local_path = Path(source.url) / cand.source_path
                            else:
                                local_path = Path(cand.url)

                            f_bytes = local_path.read_bytes()
                            fetched = FetchedFile(
                                content=f_bytes,
                                filename=cand.filename,
                                content_type="application/pdf",
                                final_url=cand.url,
                            )
                        except Exception as exc:
                            failure = IngestFailure(
                                job_id=job.id,
                                failure_type=JenisKegagalan.sumber_tidak_dapat_diakses,
                                reason_code="sumber_tidak_dapat_diakses",
                                original_filename=cand.filename,
                                source_url=cand.url,
                                message=f"Gagal membaca berkas lokal: {exc}",
                                is_retryable=False,
                                ingest_options={
                                    "fetch_url": cand.url,
                                    "scan_id": session.id,
                                    "access_classification": source.default_access_classification.value if source else "publik",
                                    "document_role": source.default_document_role.value if source else "corpus_eksisting",
                                },
                            )
                            db.add(failure)
                            db.flush()
                            cand.pull_outcome = "gagal"
                            cand.failure_id = failure.id
                            cand.message = str(exc)
                            job.failed_count += 1
                            job.processed_count += 1
                            if job.processed_count % settings.job_progress_commit_every == 0:
                                db.commit()
                            continue
                    else:
                        try:
                            fetched = crawler.fetch(cand.url, max_bytes=settings.max_fetch_bytes)
                        except FetchTooLargeError as fle:
                            failure = IngestFailure(
                                job_id=job.id,
                                failure_type=JenisKegagalan.format_tidak_didukung,
                                reason_code="ukuran_melebihi_batas",
                                original_filename=cand.filename,
                                source_url=cand.url,
                                message=str(fle),
                                is_retryable=False,
                                ingest_options={
                                    "fetch_url": cand.url,
                                    "scan_id": session.id,
                                    "access_classification": source.default_access_classification.value if source else "publik",
                                    "document_role": source.default_document_role.value if source else "corpus_eksisting",
                                },
                            )
                            db.add(failure)
                            db.flush()
                            cand.pull_outcome = "gagal"
                            cand.failure_id = failure.id
                            cand.message = str(fle)
                            job.failed_count += 1
                            job.processed_count += 1
                            if job.processed_count % settings.job_progress_commit_every == 0:
                                db.commit()
                            continue

                        except (BlockedUrlError, CrawlerError, Exception) as exc:
                            is_retry = not isinstance(exc, BlockedUrlError)
                            failure = IngestFailure(
                                job_id=job.id,
                                failure_type=JenisKegagalan.sumber_tidak_dapat_diakses,
                                reason_code="sumber_tidak_dapat_diakses",
                                original_filename=cand.filename,
                                source_url=cand.url,
                                message=f"Gagal mengunduh: {exc}",
                                is_retryable=is_retry,
                                ingest_options={
                                    "fetch_url": cand.url,
                                    "scan_id": session.id,
                                    "access_classification": source.default_access_classification.value if source else "publik",
                                    "document_role": source.default_document_role.value if source else "corpus_eksisting",
                                },
                            )
                            db.add(failure)
                            db.flush()
                            cand.pull_outcome = "gagal"
                            cand.failure_id = failure.id
                            cand.message = str(exc)
                            job.failed_count += 1
                            job.processed_count += 1
                            if job.processed_count % settings.job_progress_commit_every == 0:
                                db.commit()
                            continue

                    # 2. Proses berkas sesuai tujuan
                    if session.destination == TujuanTarik.knowledge_base:
                        norm_source_url = cand.url if cand.url.startswith("file://") else normalize_url(cand.url)
                        item = IngestItem(
                            filename=fetched.filename,
                            content=fetched.content,
                            source_url=norm_source_url,
                        )
                        doc_meta = DocumentMetadataInput(
                            title=cand.document_title or cand.filename,
                            regulation_number=cand.regulation_number,
                            regulation_type=cand.regulation_type,
                            release_date=cand.release_date,
                            bidang=cand.bidang,
                            status_keberlakuan=cand.status_keberlakuan,
                        )
                        opts = IngestOptions(
                            access_classification=source.default_access_classification if source else KlasifikasiAkses.publik,
                            document_role=source.default_document_role if source else PeranDokumen.corpus_eksisting,
                            category_id=session.category_id or (job.category_id if job else None),
                            metadata=doc_meta,
                            naming_format=session.naming_format,
                            naming_separator=session.naming_separator,
                            doc_kind=cand.doc_kind,
                        )
                        res = ingest_svc.ingest_one(job, item, opts, suppress_failure_hooks=False)
                        
                        outcome_indonesia_map = {
                            ItemOutcome.success: "berhasil",
                            ItemOutcome.duplicate: "duplikat",
                            ItemOutcome.failed: "gagal",
                            ItemOutcome.requeued: "antrian",
                        }
                        cand.pull_outcome = outcome_indonesia_map.get(res.outcome, res.outcome.value)
                        cand.document_id = res.document_id
                        cand.message = res.message

                        if res.outcome == ItemOutcome.success:
                            job.success_count += 1
                        elif res.outcome == ItemOutcome.duplicate:
                            job.duplicate_count += 1
                        else:
                            job.failed_count += 1
                            f_row = (
                                db.query(IngestFailure)
                                .filter(IngestFailure.job_id == job.id, IngestFailure.source_url == norm_source_url)
                                .order_by(IngestFailure.id.desc())
                                .first()
                            )
                            if f_row:
                                cand.failure_id = f_row.id

                    elif session.destination == TujuanTarik.unduh_folder:
                        try:
                            validate_pdf(fetched.filename, fetched.content, settings.max_fetch_bytes)
                            safe_hint = sanitize_filename(fetched.filename)
                            rel_path = storage.save_pdf(
                                fetched.content,
                                filename_hint=safe_hint,
                                subdir=f"exports/scan_{session.id}",
                            )
                            cand.pull_outcome = "diunduh"
                            cand.export_path = rel_path
                            cand.message = "Berkas berhasil diunduh ke folder ekspor."
                            job.success_count += 1
                        except FileValidationError as fve:
                            failure = IngestFailure(
                                job_id=job.id,
                                failure_type=JenisKegagalan.format_tidak_didukung,
                                reason_code=fve.code.value,
                                original_filename=cand.filename,
                                source_url=cand.url,
                                message=fve.message,
                                is_retryable=False,
                            )
                            db.add(failure)
                            db.flush()
                            cand.pull_outcome = "gagal"
                            cand.failure_id = failure.id
                            cand.message = fve.message
                            job.failed_count += 1

                    job.processed_count += 1
                    if job.processed_count % settings.job_progress_commit_every == 0:
                        db.commit()

                # 3. Selesaikan job dan sesi
                db.refresh(session)
                job.finished_at = datetime.now(timezone.utc)
                if session.cancel_requested:
                    session.status = StatusPindai.dibatalkan
                    job.status = StatusJobIngest.gagal
                elif job.success_count == 0 and job.duplicate_count == 0 and job.failed_count > 0:
                    session.status = StatusPindai.selesai
                    job.status = StatusJobIngest.gagal
                else:
                    session.status = StatusPindai.selesai
                    job.status = StatusJobIngest.selesai

                session.finished_at = datetime.now(timezone.utc)

                if source:
                    source.last_run_at = datetime.now(timezone.utc)
                    source.last_run_status = "selesai" if session.status == StatusPindai.selesai else "gagal"
                    # UAT 1.5a: rincian baru/sudah ada/mungkin ada dari sesi pindai yang sama tetap dimuat,
                    # agar tidak hilang dari kartu sumber setelah penarikan.
                    source.last_run_message = (
                        f"Dipindai: {session.pages_visited} halaman, {session.candidates_total} PDF "
                        f"(baru {session.candidates_new}, sudah ada {session.candidates_existing}, "
                        f"mungkin ada {session.candidates_uncertain}). "
                        f"Ditarik ({session.destination.value if session.destination else '-'}): "
                        f"{job.success_count} berhasil, {job.duplicate_count} duplikat, {job.failed_count} gagal."
                    )

                db.commit()
                logger.info(f"[Pull] Sesi #{session.id} penarikan selesai: {job.success_count} success, {job.duplicate_count} duplicate, {job.failed_count} failed.")

            except Exception as e:
                logger.exception(f"[Pull] Kesalahan fatal saat eksekusi penarikan sesi #{session.id}: {e}")
                session.status = StatusPindai.gagal
                session.error_message = str(e)
                session.finished_at = datetime.now(timezone.utc)
                if job:
                    job.status = StatusJobIngest.gagal
                    job.finished_at = datetime.now(timezone.utc)
                if source:
                    source.last_run_status = "gagal"
                    source.last_run_message = f"Gagal penarikan: {e}"
                db.commit()

            finally:
                fetched = item = f_bytes = None
                catat_memori(f"job tarik sesi #{scan_id}")
                if lock_conn is not None:
                    try:
                        if lock_acquired and lock_key is not None:
                            try:
                                unlocked = lock_conn.execute(
                                    text("SELECT pg_advisory_unlock(:ns, :key)"),
                                    {"ns": lock_ns, "key": lock_key},
                                ).scalar()
                                if not unlocked:
                                    logger.warning(
                                        f"[Pull] pg_advisory_unlock({lock_ns}, {lock_key}) mengembalikan False."
                                    )
                            except Exception as e:
                                logger.warning(f"[Pull] Gagal memanggil pg_advisory_unlock: {e}")
                    finally:
                        try:
                            lock_conn.close()
                        except Exception as e:
                            logger.warning(f"[Pull] Gagal menutup lock_conn: {e}")

    def cancel_scan(
        self,
        scan_id: int,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> ScanSession:
        """
        [US-16] Membatalkan sesi pemindaian atau penarikan yang sedang berjalan atau antrian.
        """
        session = self.db.query(ScanSession).filter(ScanSession.id == scan_id).first()
        if not session:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sesi pemindaian dengan ID {scan_id} tidak ditemukan.",
            )

        if session.status not in (
            StatusPindai.antrian,
            StatusPindai.memindai,
            StatusPindai.siap_dipilih,
            StatusPindai.menarik,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sesi pemindaian dengan status '{session.status.value}' tidak dapat dibatalkan.",
            )

        if session.status in (StatusPindai.antrian, StatusPindai.siap_dipilih):
            session.status = StatusPindai.dibatalkan
            session.finished_at = datetime.now(timezone.utc)
        else:
            session.cancel_requested = True

        record_audit(
            self.db,
            action=CANCEL_SCAN,
            user_id=actor_user_id,
            target_resource=f"scan:{session.id}",
            detail={"status_sebelumnya": session.status.value},
            ip_address=ip_address,
            commit=False,
        )

        self.db.commit()
        self.db.refresh(session)
        return session

    def build_export_zip(
        self,
        scan_id: int,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> io.BytesIO:
        """
        [US-16] Membangun berkas arsip ZIP dari hasil penarikan tujuan unduh_folder.
        """
        session = self.db.query(ScanSession).filter(ScanSession.id == scan_id).first()
        if not session:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sesi pemindaian dengan ID {scan_id} tidak ditemukan.",
            )

        if session.destination != TujuanTarik.unduh_folder:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pengunduhan berkas ZIP hanya tersedia untuk sesi dengan tujuan 'unduh_folder'.",
            )

        if session.status != StatusPindai.selesai:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Berkas ZIP hanya dapat diunduh saat sesi berstatus 'selesai' (status saat ini: '{session.status.value}').",
            )

        candidates = (
            self.db.query(ScanCandidate)
            .filter(
                ScanCandidate.scan_id == scan_id,
                ScanCandidate.pull_outcome.in_(["diunduh", "downloaded"]),
                ScanCandidate.export_path.isnot(None),
            )
            .all()
        )

        storage = get_storage_service()
        zip_buffer = io.BytesIO()
        used_names: Dict[str, int] = {}

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            for cand in candidates:
                if not storage.exists(cand.export_path):
                    continue
                try:
                    file_bytes = storage.read_pdf(cand.export_path)
                    if session.naming_format:
                        input_data = NamingInput(
                            title=None,
                            original_filename=cand.filename,
                        )
                        base_name = build_standard_filename(
                            input_data,
                            naming_format=session.naming_format,
                            naming_separator=session.naming_separator or " ",
                        )
                    else:
                        base_name = sanitize_filename(cand.filename)
                        if not base_name.lower().endswith(".pdf"):
                            base_name += ".pdf"

                    # Jaga keunikan nama dalam ZIP
                    if base_name in used_names:
                        used_names[base_name] += 1
                        stem, ext = base_name.rsplit(".", 1)
                        zip_name = f"{stem}_{used_names[base_name]}.{ext}"
                    else:
                        used_names[base_name] = 0
                        zip_name = base_name

                    zip_file.writestr(zip_name, file_bytes)
                except Exception as e:
                    logger.warning(f"Gagal memasukkan berkas '{cand.export_path}' ke ZIP: {e}")

        zip_buffer.seek(0)

        record_audit(
            self.db,
            action=DOWNLOAD_SCAN_EXPORT,
            user_id=actor_user_id,
            target_resource=f"scan:{session.id}",
            detail={"files_count": len(candidates)},
            ip_address=ip_address,
            commit=True,
        )

        return zip_buffer

    # ==================== MODE PUSH INTERNAL API ====================

    def claim_push_scans(self, limit: int = 1) -> List[ScanSession]:
        """
        [US-16, Data/ML Push API] Mengklaim sesi antrian bermode push dengan FOR UPDATE SKIP LOCKED.
        """
        limit = max(1, min(limit, 5))
        claimed_sessions = (
            self.db.query(ScanSession)
            .filter(
                ScanSession.mode == "push",
                ScanSession.status == StatusPindai.antrian,
            )
            .with_for_update(skip_locked=True)
            .limit(limit)
            .all()
        )

        now = datetime.now(timezone.utc)
        for s in claimed_sessions:
            s.status = StatusPindai.memindai
            s.claimed_at = now
            s.started_at = now

        self.db.commit()
        for s in claimed_sessions:
            self.db.refresh(s)
        return claimed_sessions

    def push_candidates(self, scan_id: int, payload: InternalCandidatesBatchIn) -> ScanSession:
        """
        [US-16, Data/ML Push API] Menerima batch kandidat hasil crawling dari worker push eksternal.
        """
        session = self.db.query(ScanSession).filter(ScanSession.id == scan_id).first()
        if not session:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sesi pemindaian dengan ID {scan_id} tidak ditemukan.",
            )

        if session.status != StatusPindai.memindai:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sesi pemindaian tidak dalam status 'memindai' (status saat ini: '{session.status.value}').",
            )

        if payload.error:
            session.status = StatusPindai.gagal
            session.error_message = payload.error
            session.finished_at = datetime.now(timezone.utc)
            self.db.commit()
            return session

        session.pages_visited = payload.pages_visited
        if payload.errors:
            current_errors = list(session.errors or [])
            current_errors.extend(payload.errors)
            session.errors = current_errors

        if payload.truncated:
            session.truncated = True

        # Upsert candidates
        for cand_in in payload.candidates:
            norm_url = normalize_url(cand_in.url)
            try:
                guard_url(norm_url, allow_private=settings.crawl_allow_private_networks)
            except BlockedUrlError as bue:
                current_errors = list(session.errors or [])
                current_errors.append(f"Kandidat '{norm_url}' dibuang karena terblokir SSRF: {bue}")
                session.errors = current_errors
                continue

            url_hash = hashlib.sha256(norm_url.encode("utf-8")).hexdigest()
            existing = (
                self.db.query(ScanCandidate)
                .filter(ScanCandidate.scan_id == scan_id, ScanCandidate.url_hash == url_hash)
                .first()
            )
            if existing:
                existing.filename = cand_in.filename
                existing.size_bytes = cand_in.size_bytes
                existing.depth = cand_in.depth
                existing.found_on_page = cand_in.found_on_page
                existing.document_title = cand_in.document_title
                existing.detail_url = cand_in.detail_url
                existing.final_url = cand_in.final_url
                existing.doc_kind = cand_in.doc_kind or "utama"
                existing.regulation_number = cand_in.regulation_number
                existing.regulation_type = cand_in.regulation_type
                existing.bidang = cand_in.bidang
                existing.sub_bidang = cand_in.sub_bidang
                existing.release_date = cand_in.release_date
                existing.regulation_year = getattr(cand_in, "regulation_year", None)
                existing.status_keberlakuan = getattr(cand_in, "status_keberlakuan", "tidak_diketahui") or "tidak_diketahui"
                existing.size_source = cand_in.size_source or "unknown"
                existing.source_path = cand_in.source_path
                clip_to_columns(existing)
            else:
                c_yr = getattr(cand_in, "regulation_year", None) or extract_regulation_year(
                    regulation_number=cand_in.regulation_number,
                    title=cand_in.document_title,
                    filename=cand_in.filename,
                    release_date=cand_in.release_date,
                )
                new_cand = ScanCandidate(
                    scan_id=scan_id,
                    url=norm_url,
                    url_hash=url_hash,
                    filename=cand_in.filename,
                    size_bytes=cand_in.size_bytes,
                    found_on_page=cand_in.found_on_page,
                    depth=cand_in.depth,
                    document_title=cand_in.document_title,
                    detail_url=cand_in.detail_url,
                    final_url=cand_in.final_url,
                    doc_kind=cand_in.doc_kind or "utama",
                    regulation_number=cand_in.regulation_number,
                    regulation_type=cand_in.regulation_type,
                    bidang=cand_in.bidang,
                    sub_bidang=cand_in.sub_bidang,
                    release_date=cand_in.release_date,
                    effective_date=getattr(cand_in, "effective_date", None),
                    regulation_year=c_yr,
                    match_warning=getattr(cand_in, "match_warning", None),
                    status_keberlakuan=getattr(cand_in, "status_keberlakuan", "tidak_diketahui") or "tidak_diketahui",
                    size_source=cand_in.size_source or "unknown",
                    source_path=cand_in.source_path,
                )
                clip_to_columns(new_cand)
                self.db.add(new_cand)

        self.db.flush()

        if payload.done:
            self._compare_candidates_with_kb(session, self.db)
            session.scanned_at = datetime.now(timezone.utc)
            session.status = StatusPindai.siap_dipilih

            source = self.db.query(ScrapingSource).filter(ScrapingSource.id == session.source_id).first() if session.source_id else None
            if source:
                source.last_run_at = datetime.now(timezone.utc)
                source.last_run_status = "selesai"
                source.last_run_message = (
                    f"Dipindai (push): {session.pages_visited} halaman, {session.candidates_total} PDF "
                    f"(baru {session.candidates_new}, sudah ada {session.candidates_existing}, "
                    f"mungkin ada {session.candidates_uncertain})."
                )

        self.db.commit()
        self.db.refresh(session)
        return session


def mode_pindai(crawler_backend: str, source, url: str, adapter: Optional[str] = None) -> str:
    """Mode sesi pindai. Mode push dilayani worker pipeline (tahan restart backend), tetapi
    worker itu hanya memindai situs web: folder lokal dan tautan berbagi OneDrive tetap
    dipindai di backend, kalau tidak sesinya menunggu selamanya (temuan UAT Bebas 2)."""
    if crawler_backend != "push":
        return crawler_backend
    from app.crawlers.registry import detect_adapter_from_url

    if source is not None and source.source_type in (JenisSumber.folder_lokal, JenisSumber.onedrive_public):
        return "simple_http"
    if (adapter or detect_adapter_from_url(url) or "") == "onedrive_share":
        return "simple_http"
    return "push"


def recover_stuck_scan_sessions(db: Session, stuck_minutes: int = 15, is_startup: bool = False) -> int:
    """
    Memulihkan sesi pemindaian dan job penarikan yang macet saat startup server atau batas waktu terlampaui.
    - is_startup=True: memulihkan semua sesi 'memindai' / 'menarik' yang tidak punya proses hidup, serta sesi
      'antrian' non-push (tugas latarnya ikut hilang saat proses berhenti, sehingga sesi tidak akan pernah jalan
      dan mengunci sumber). Sesi 'antrian' bermode push tidak disentuh: ia menunggu diklaim crawler eksternal.
    - is_startup=False: memulihkan sesi tanpa pembaruan (updated_at) selama > stuck_minutes (default 15 menit).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=stuck_minutes)
    status_macet = ScanSession.status.in_([StatusPindai.memindai, StatusPindai.menarik])
    if is_startup:
        antrian_non_push = (ScanSession.status == StatusPindai.antrian) & (
            func.coalesce(ScanSession.mode, "") != "push"
        )
        query = db.query(ScanSession).filter(status_macet | antrian_non_push)
    else:
        query = db.query(ScanSession).filter(status_macet)
    if not is_startup:
        last_active = func.coalesce(ScanSession.updated_at, ScanSession.started_at, ScanSession.created_at)
        query = query.filter(last_active < cutoff)

    stuck_sessions = query.all()

    recovered = 0
    err_msg = (
        "Dihentikan karena server dimulai ulang."
        if is_startup
        else f"Dihentikan karena server dimulai ulang. Batas waktu aktivitas terlampaui (> {stuck_minutes} menit)."
    )

    for s in stuck_sessions:
        s.status = StatusPindai.gagal
        s.error_message = err_msg
        s.finished_at = datetime.now(timezone.utc)

        source = db.query(ScrapingSource).filter(ScrapingSource.id == s.source_id).first() if s.source_id else None
        if source:
            source.last_run_status = "gagal"
            source.last_run_message = err_msg

        if s.pull_job_id:
            job = db.query(JobIngest).filter(JobIngest.id == s.pull_job_id).first()
            if job and job.status in (StatusJobIngest.antrian, StatusJobIngest.berjalan):
                job.status = StatusJobIngest.gagal
                job.finished_at = datetime.now(timezone.utc)

        recovered += 1

    # Jika startup, pulihkan juga job scraping/tarik yang tertinggal di status antrian/berjalan
    if is_startup:
        orphan_jobs = (
            db.query(JobIngest)
            .filter(
                JobIngest.job_type == JenisJobIngest.scraping,
                JobIngest.status.in_([StatusJobIngest.antrian, StatusJobIngest.berjalan]),
            )
            .all()
        )
        for oj in orphan_jobs:
            oj.status = StatusJobIngest.gagal
            oj.finished_at = datetime.now(timezone.utc)

    if recovered > 0:
        db.commit()
        logger.info(f"Berhasil memulihkan {recovered} sesi pemindaian yang macet (is_startup={is_startup}).")

    return recovered
