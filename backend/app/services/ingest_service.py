"""
app/services/ingest_service.py
Layanan pipeline ingest terpadu untuk pemrosesan berkas PDF regulasi dan draft kajian.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import enum
import logging
from typing import Optional, List, Dict, Any
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.memori import catat_memori
from app.database import get_db
from app.models.category import Category
from app.models.document import Document
from app.models.enums import (
    JenisJobIngest,
    KlasifikasiAkses,
    PeranDokumen,
    StatusJobIngest,
    StatusKeberlakuan,
    StatusPemrosesan,
)
from app.models.job_ingest import JobIngest
from app.services.audit_service import record_audit, UPLOAD_DOCUMENT, PUBLIKASI_DRAFT
from app.services.bidang_baku import normalisasi_bidang
from app.services.file_validation import (
    FileFingerprint,
    FileRejectCode,
    FileValidationError,
    fingerprint,
    validate_pdf,
)
from app.services.isi_regulasi_service import (
    KODE_BUKAN_REGULASI,
    KODE_TEKS_TIDAK_TERBACA,
    PESAN_BUKAN_REGULASI,
    PESAN_TEKS_TIDAK_TERBACA,
    nilai_isi_pdf,
)
from app.services.naming_service import NamingInput, build_standard_filename
from app.services.storage_service import StorageService, get_storage_service
from app.crawlers.url_utils import extract_regulation_year

logger = logging.getLogger("hero")


class ItemOutcome(str, enum.Enum):
    success = "success"
    duplicate = "duplicate"
    failed = "failed"
    requeued = "requeued"


@dataclass
class IngestItem:
    filename: str
    content: bytes
    source_url: Optional[str] = None


@dataclass
class DocumentMetadataInput:
    """Metadata spesifik per dokumen (hanya untuk unggahan berkas tunggal)."""
    title: Optional[str] = None
    regulation_number: Optional[str] = None
    regulation_type: Optional[str] = None
    release_date: Optional[date] = None
    bidang: Optional[str] = None
    status_keberlakuan: Optional[StatusKeberlakuan] = None
    status_source: Optional[str] = None


@dataclass
class IngestOptions:
    access_classification: KlasifikasiAkses
    document_role: PeranDokumen
    category_id: Optional[int] = None
    metadata: Optional[DocumentMetadataInput] = None
    naming_format: Optional[List[str]] = None
    naming_separator: Optional[str] = None
    persetujuan_publik: Optional[Dict[str, Any]] = None
    periksa_isi: bool = False  # tolak berkas yang jelas bukan regulasi; hanya diisi endpoint unggah manual
    # Peran berkas dari kandidat pindaian (ScanCandidate.doc_kind). abstrak/faq/lampiran -> disimpan sebagai
    # LAMPIRAN dokumen induk. None (unggah manual, sinkron tanpa doc_kind) -> heuristik judul/nama berkas saja.
    doc_kind: Optional[str] = None
    # Unggah draf ulang berkas yang sama dengan draf NONAKTIF -> draf lama diaktifkan kembali otomatis.
    # Hanya diisi endpoint unggah manual (job_type unggah_manual); sinkron folder, tarik kandidat, dan
    # coba ulang kegagalan tidak pernah mengaktifkan dokumen.
    aktifkan_draf_nonaktif: bool = False


PERAN_DRAFT = PeranDokumen.draft_kajian.value
PERAN_KB = PeranDokumen.corpus_eksisting.value
ALASAN_AKTIVASI_OTOMATIS_DRAF = "diaktifkan kembali otomatis karena berkas yang sama diunggah ulang sebagai draf"


def _nilai_peran(peran: Any) -> Optional[str]:
    """Nilai string peran dokumen (enum PeranDokumen atau string)."""
    if peran is None:
        return None
    return peran.value if hasattr(peran, "value") else str(peran)


# doc_kind kandidat -> attachment_label. "Lampiran" memakai label heuristik ("Lampiran II") bila ada.
LABEL_LAMPIRAN_DOC_KIND = {"abstrak": "Abstrak", "faq": "FAQ", "lampiran": "Lampiran"}


@dataclass
class ItemResult:
    filename: str
    outcome: ItemOutcome
    message: str
    reason_code: Optional[str] = None
    document_id: Optional[int] = None
    duplicate_of_document_id: Optional[int] = None
    file_hash: Optional[str] = None
    file_size_bytes: Optional[int] = None
    extra: dict = field(default_factory=dict)


@dataclass
class BatchResult:
    job: JobIngest
    results: List[ItemResult]

    @property
    def success_count(self) -> int:
        return sum(1 for r in self.results if r.outcome == ItemOutcome.success)

    @property
    def duplicate_count(self) -> int:
        return sum(1 for r in self.results if r.outcome == ItemOutcome.duplicate)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if r.outcome == ItemOutcome.failed)


class IngestService:
    def __init__(
        self,
        db: Session,
        storage: StorageService,
        max_upload_bytes: int = settings.max_upload_bytes,
    ):
        self.db = db
        self.storage = storage
        self.max_upload_bytes = max_upload_bytes

    def start_job(
        self,
        job_type: JenisJobIngest,
        source_ref: Optional[str],
        triggered_by: Optional[str],
    ) -> JobIngest:
        """Membuat dan menyimpan record JobIngest baru dengan status 'berjalan'."""
        job = JobIngest(
            job_type=job_type,
            source_ref=source_ref[:255] if source_ref else None,
            triggered_by=triggered_by[:100] if triggered_by else "system",
            status=StatusJobIngest.berjalan,
            total_found=0,
            processed_count=0,
            success_count=0,
            duplicate_count=0,
            failed_count=0,
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def finish_job(self, job: JobIngest, results: Optional[List[ItemResult]] = None) -> JobIngest:
        """Menyelesaikan status JobIngest dan menghitung ringkasan eksekusi."""
        if results is not None:
            job.success_count = sum(1 for r in results if r.outcome == ItemOutcome.success)
            job.duplicate_count = sum(1 for r in results if r.outcome == ItemOutcome.duplicate)
            job.failed_count = sum(1 for r in results if r.outcome == ItemOutcome.failed)
            job.processed_count = len(results)
            if (job.total_found or 0) < job.processed_count:
                job.total_found = job.processed_count
        else:
            calc_processed = (job.success_count or 0) + (job.duplicate_count or 0) + (job.failed_count or 0)
            if job.processed_count == 0 and calc_processed > 0:
                job.processed_count = calc_processed
            if (job.total_found or 0) < job.processed_count:
                job.total_found = job.processed_count

        job.finished_at = datetime.now(timezone.utc)

        # Status 'gagal' hanya jika sama sekali tidak ada yang berhasil/duplikat dan ada yang gagal
        if job.success_count == 0 and job.duplicate_count == 0 and job.failed_count > 0:
            job.status = StatusJobIngest.gagal
        else:
            job.status = StatusJobIngest.selesai

        self.db.commit()
        self.db.refresh(job)
        return job

    def _on_item_failed(
        self,
        job: JobIngest,
        item: IngestItem,
        result: ItemResult,
        options: IngestOptions,
    ) -> None:
        """
        Hook untuk pencatatan log kegagalan dan pendaftaran antrian retry pada Langkah 2.
        """
        try:
            from app.services.failure_service import FailureService
            svc = FailureService(self.db, self.storage)
            failure = svc.record_failure(job, item, result, options)
            if failure:
                result.extra["failure_id"] = failure.id
        except Exception as exc:
            logger.exception("Error pada hook _on_item_failed: %s", exc)

    def _on_item_duplicate(
        self,
        job: JobIngest,
        item: IngestItem,
        result: ItemResult,
        options: IngestOptions,
    ) -> None:
        """
        Hook untuk penanganan item duplikat pada Langkah 2.
        """
        try:
            from app.services.failure_service import FailureService
            svc = FailureService(self.db, self.storage)
            failure = svc.record_duplicate(job, item, result, options)
            if failure:
                result.extra["failure_id"] = failure.id
        except Exception as exc:
            logger.exception("Error pada hook _on_item_duplicate: %s", exc)

    def _cari_dokumen_hash_sama(self, fp: FileFingerprint) -> Optional[Document]:
        """Dokumen (aktif maupun nonaktif, peran apa pun) dengan hash SHA-256 + ukuran yang sama (uq_documents_hash_size)."""
        return (
            self.db.query(Document)
            .filter(
                Document.file_hash == fp.sha256,
                Document.file_size_bytes == fp.size_bytes,
            )
            .first()
        )

    def _tangani_duplikat(
        self,
        job: JobIngest,
        item: IngestItem,
        options: IngestOptions,
        existing: Document,
        fp: FileFingerprint,
        *,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        suppress_failure_hooks: bool = False,
        race: bool = False,
    ) -> ItemResult:
        """
        Menyusun hasil 'duplicate' untuk berkas yang hash + ukurannya sudah ada di tabel documents.
        Satu berkas hanya boleh ada satu baris (constraint global), jadi aturannya per peran dan status:
        - draf -> draf aktif: duplikat, pesan awam menunjuk Draft #id yang sudah ada.
        - draf -> draf NONAKTIF (unggah manual, bukan duplikat identitas): draf lama diaktifkan kembali otomatis.
        - draf -> draf nonaktif karena duplikat identitas (`duplicate_of_id` terisi): tidak diaktifkan.
        - lintas peran (draf <-> KB): tetap ditolak, pesan menyebut peran dokumen yang sudah ada.
        - KB -> KB aktif: pesan teknis lama (`pesan_lama`, dipakai juga ingest massal/scraping).
        - KB -> KB nonaktif: tidak diaktifkan (keputusan kurasi), pesan menyebut alasan penonaktifan.
        Dipakai oleh cek awal dan cek ulang race condition.
        """
        peran_unggah = _nilai_peran(options.document_role)
        peran_ada = _nilai_peran(existing.document_role)
        doc_id = existing.id
        ref_label = existing.regulation_number or existing.title or f"ID {doc_id}"
        judul = existing.title or existing.regulation_number or f"dokumen #{doc_id}"
        alasan_nonaktif = (existing.deactivated_reason or "").strip()
        teks_alasan = f" (alasan: {alasan_nonaktif})" if alasan_nonaktif else " (alasan tidak tercatat)"
        pesan_lama = (
            f"Dokumen duplikat{' (race condition)' if race else ''}: hash SHA-256 dan ukuran {fp.size_bytes} byte "
            f"sama dengan dokumen ID {doc_id} ({ref_label})."
        )
        diaktifkan_kembali = False

        if peran_unggah == PERAN_DRAFT and peran_ada == PERAN_DRAFT:
            if existing.is_active:
                msg = (
                    f"Berkas ini sama persis dengan Draft #{doc_id} ({judul}) yang sudah ada. "
                    "Buka draft tersebut untuk melihat hasil analisanya."
                )
            elif existing.duplicate_of_id is not None:
                msg = (
                    f"Berkas ini sama dengan Draft #{doc_id} yang dinonaktifkan karena terdeteksi duplikat identitas "
                    f"dari dokumen #{existing.duplicate_of_id}. Draft tersebut tidak diaktifkan otomatis; buka dokumen "
                    f"#{existing.duplicate_of_id}, atau minta Admin KB mengaktifkan kembali Draft #{doc_id} bila memang diperlukan."
                )
            else:
                if options.aktifkan_draf_nonaktif:
                    diaktifkan_kembali = self._aktifkan_draf_otomatis(
                        job, item, existing, actor_user_id=actor_user_id, ip_address=ip_address,
                    )
                if diaktifkan_kembali:
                    msg = (
                        f"Berkas ini sama dengan Draft #{doc_id} yang sebelumnya dinonaktifkan. "
                        "Draft tersebut diaktifkan kembali; buka hasilnya untuk melanjutkan."
                    )
                else:
                    msg = (
                        f"Berkas ini sama dengan Draft #{doc_id} yang dinonaktifkan{teks_alasan}. "
                        "Draft tersebut tidak diaktifkan otomatis; aktifkan kembali dari daftar dokumen bila diperlukan."
                    )
        elif peran_unggah == PERAN_DRAFT and peran_ada == PERAN_KB:
            if existing.is_active:
                msg = (
                    f"Berkas ini sudah ada di Knowledge Base sebagai dokumen #{doc_id} ({judul}). "
                    "Untuk menganalisanya, buka dokumen tersebut dari Knowledge Base."
                )
            else:
                msg = (
                    f"Berkas ini sudah ada di Knowledge Base sebagai dokumen #{doc_id} ({judul}) yang dinonaktifkan"
                    f"{teks_alasan}. Aktifkan kembali dari Knowledge Base bila diperlukan, lalu buka dokumen tersebut "
                    "untuk menganalisanya."
                )
        elif peran_unggah == PERAN_KB and peran_ada == PERAN_DRAFT:
            msg = (
                f"Berkas ini sudah ada sebagai Draft Analisa #{doc_id} ({judul}); tidak bisa sekaligus dimasukkan ke "
                "Knowledge Base."
                + ("" if existing.is_active else " Draft tersebut saat ini nonaktif.")
                + " Buka draft tersebut dari menu Analisa Regulasi, atau unggah berkas versi resmi (berbeda) ke Knowledge Base."
            )
        elif not existing.is_active:
            msg = (
                f"Berkas ini sama dengan dokumen #{doc_id} ({judul}) di Knowledge Base yang dinonaktifkan{teks_alasan}. "
                "Dokumen tersebut tidak diaktifkan otomatis; aktifkan kembali dari Knowledge Base bila diperlukan."
            )
        else:
            msg = pesan_lama

        duplikat_aktif = bool(existing.is_active)

        # Catat audit UPLOAD_DOCUMENT hasil duplikat
        try:
            record_audit(
                self.db,
                action=UPLOAD_DOCUMENT,
                user_id=actor_user_id,
                target_resource=f"document:{doc_id}",
                detail={
                    "hasil": "duplikat",
                    "duplikat_dari": doc_id,
                    "alasan": "hash_dan_ukuran",
                    "nama_berkas_asli": item.filename,
                    "sha256": fp.sha256,
                    "ukuran_byte": fp.size_bytes,
                    "sumber": {
                        "jenis": job.job_type.value if hasattr(job.job_type, "value") else str(job.job_type),
                        "source_id": job.source_id,
                        "job_id": job.id,
                    },
                    "duplikat_peran": peran_ada,
                    "duplikat_aktif": duplikat_aktif,
                    "diaktifkan_kembali": diaktifkan_kembali,
                },
                ip_address=ip_address,
                commit=True,
            )
        except Exception as audit_err:
            logger.warning(
                "Gagal mencatat audit UPLOAD_DOCUMENT duplikat%s: %s", " race" if race else "", audit_err
            )

        result = ItemResult(
            filename=item.filename,
            outcome=ItemOutcome.duplicate,
            message=msg,
            reason_code="duplikat",
            document_id=doc_id,
            duplicate_of_document_id=doc_id,
            file_hash=fp.sha256,
            file_size_bytes=fp.size_bytes,
            extra={
                "regulation_number": existing.regulation_number,
                "title": existing.title,
                "duplikat_peran": peran_ada,
                "duplikat_aktif": duplikat_aktif,
                "diaktifkan_kembali": diaktifkan_kembali,
            },
        )
        if not suppress_failure_hooks:
            self._on_item_duplicate(job, item, result, options)
        return result

    def _aktifkan_draf_otomatis(
        self,
        job: JobIngest,
        item: IngestItem,
        draf: Document,
        *,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> bool:
        """Aktifkan kembali draf nonaktif (mekanisme yang sama dengan PUT /documents/{id}/active). True bila berhasil."""
        from app.services.document_service import activate_document

        try:
            berubah = activate_document(
                self.db,
                draf,
                reason=ALASAN_AKTIVASI_OTOMATIS_DRAF,
                user_id=actor_user_id,
                ip_address=ip_address,
                commit=False,
                detail_tambahan={
                    "otomatis": True,
                    "pemicu": "unggah_ulang_draf",
                    "alasan_nonaktif_sebelumnya": draf.deactivated_reason,
                    "nama_berkas_asli": item.filename,
                    "job_id": job.id,
                },
            )
            self.db.commit()
            self.db.refresh(draf)
            return berubah
        except Exception as exc:
            logger.exception("Gagal mengaktifkan kembali draf #%s secara otomatis: %s", draf.id, exc)
            self.db.rollback()
            try:
                self.db.refresh(draf)
            except Exception:
                pass
            return False

    def ingest_one(
        self,
        job: JobIngest,
        item: IngestItem,
        options: IngestOptions,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        suppress_failure_hooks: bool = False,
    ) -> ItemResult:
        """Memproses satu item berkas PDF (lihat `_ingest_one`) lalu mencatat pemakaian memori proses."""
        try:
            return self._ingest_one(job, item, options, actor_user_id, ip_address, suppress_failure_hooks)
        finally:
            catat_memori(f"ingest berkas (job #{getattr(job, 'id', None)}, {len(item.content or b'') / 1048576:.1f} MB)")

    def _ingest_one(
        self,
        job: JobIngest,
        item: IngestItem,
        options: IngestOptions,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        suppress_failure_hooks: bool = False,
    ) -> ItemResult:
        """
        Memproses satu item berkas PDF ke dalam pipeline ingest.
        Fungsi ini TIDAK AKAN me-raise exception; setiap kesalahan ditangkap dan
        dikembalikan dalam bentuk ItemResult dengan outcome 'duplicate' atau 'failed'.
        """
        # 1. Validasi berkas PDF (bentuk, lalu isi untuk unggahan manual)
        peringatan: Optional[Dict[str, str]] = None
        try:
            pdf_info = validate_pdf(item.filename, item.content, self.max_upload_bytes)
            if options.periksa_isi:
                kode_isi = nilai_isi_pdf(item.content).kode
                if kode_isi == KODE_BUKAN_REGULASI:
                    raise FileValidationError(FileRejectCode.bukan_dokumen_regulasi, PESAN_BUKAN_REGULASI)
                if kode_isi == KODE_TEKS_TIDAK_TERBACA:
                    peringatan = {"kode": kode_isi, "pesan": PESAN_TEKS_TIDAK_TERBACA}
        except FileValidationError as val_err:
            result = ItemResult(
                filename=item.filename,
                outcome=ItemOutcome.failed,
                message=val_err.message,
                reason_code=val_err.code.value,
            )
            if not suppress_failure_hooks:
                self._on_item_failed(job, item, result, options)
            return result

        # 2. Hitung fingerprint berkas (SHA-256 dan ukuran byte)
        fp: FileFingerprint = fingerprint(item.content)

        # 3. Pengecekan duplikasi di level database (ADR-05 / KEP-06: hash + ukuran)
        existing = self._cari_dokumen_hash_sama(fp)
        if existing:
            return self._tangani_duplikat(
                job, item, options, existing, fp,
                actor_user_id=actor_user_id,
                ip_address=ip_address,
                suppress_failure_hooks=suppress_failure_hooks,
            )

        # 4. Simpan PDF ke storage fisik di folder staging pdf/_inbox
        rel_path: Optional[str] = None
        try:
            # Tentukan judul dan metadata dokumen
            doc_title: str
            if options.metadata and options.metadata.title and options.metadata.title.strip():
                doc_title = options.metadata.title.strip()[:255]
            else:
                stem = Path(item.filename).stem if item.filename else "dokumen"
                doc_title = stem[:255]

            doc_reg_number = None
            if options.metadata and options.metadata.regulation_number and options.metadata.regulation_number.strip():
                doc_reg_number = options.metadata.regulation_number.strip()[:100]

            doc_reg_type = None
            if options.metadata and options.metadata.regulation_type and options.metadata.regulation_type.strip():
                doc_reg_type = options.metadata.regulation_type.strip()[:100]

            doc_release_date = options.metadata.release_date if options.metadata else None

            # Kode kategori baku (#275); nilai tak dikenal disimpan apa adanya.
            doc_bidang = normalisasi_bidang(options.metadata.bidang) if options.metadata else None
            doc_bidang = doc_bidang[:150] if doc_bidang else None

            doc_status_keberlakuan = StatusKeberlakuan.tidak_diketahui
            doc_status_source = None
            if options.metadata and options.metadata.status_keberlakuan:
                raw_sk = options.metadata.status_keberlakuan
                if isinstance(raw_sk, StatusKeberlakuan):
                    doc_status_keberlakuan = raw_sk
                elif isinstance(raw_sk, str):
                    try:
                        doc_status_keberlakuan = StatusKeberlakuan(raw_sk.strip().lower())
                    except ValueError:
                        doc_status_keberlakuan = StatusKeberlakuan.tidak_diketahui

            if options.metadata and getattr(options.metadata, "status_source", None):
                doc_status_source = options.metadata.status_source
            elif doc_status_keberlakuan != StatusKeberlakuan.tidak_diketahui:
                doc_status_source = "sumber"

            # 5. Hitung tahun regulasi dan nama baku awal berdasarkan format pilihan pengguna
            doc_regulation_year = extract_regulation_year(
                regulation_number=doc_reg_number,
                title=doc_title,
                filename=item.filename,
                release_date=doc_release_date,
            )
            naming_inp = NamingInput(
                regulation_number=doc_reg_number,
                title=doc_title,
                regulation_type=doc_reg_type,
                release_date=doc_release_date,
                bidang=doc_bidang,
                original_filename=item.filename,
                regulation_year=doc_regulation_year,
            )
            std_filename = build_standard_filename(
                naming_inp,
                naming_format=options.naming_format,
                naming_separator=options.naming_separator,
                template=settings.naming_template,
                wildcard=settings.naming_wildcard,
                max_length=settings.naming_max_length,
            )

            # 6. Simpan PDF ke storage fisik di folder staging pdf/_inbox dengan format standard_name__<hash8>.pdf
            std_stem = Path(std_filename).stem
            inbox_filename = f"{std_stem}__{fp.sha256[:8]}.pdf"
            rel_path = self.storage.save_pdf(
                item.content,
                filename_hint=inbox_filename,
                subdir="pdf/_inbox",
            )

            # 7. Validasi kategori jika diberikan
            if options.category_id is not None:
                category = (
                    self.db.query(Category)
                    .filter(Category.id == options.category_id)
                    .first()
                )
                if not category:
                    self.storage.delete(rel_path)
                    result = ItemResult(
                        filename=item.filename,
                        outcome=ItemOutcome.failed,
                        message=f"Kategori dengan ID {options.category_id} tidak ditemukan.",
                        reason_code="kategori_tidak_ditemukan",
                    )
                    if not suppress_failure_hooks:
                        self._on_item_failed(job, item, result, options)
                    return result

            # Deteksi otomatis lampiran
            from app.services.attachment_service import detect_attachment_heuristic, link_attachment, link_pending_children
            from app.services.identity_service import fallback_identity_key

            is_att, att_label = detect_attachment_heuristic(title=doc_title, original_filename=item.filename)
            label_doc_kind = LABEL_LAMPIRAN_DOC_KIND.get((options.doc_kind or "").strip().lower())
            if label_doc_kind:
                # Abstrak/FAQ/Lampiran bukan regulasi berdiri sendiri: tanpa ini mereka mendapat kunci identitas
                # induk lalu dinonaktifkan sebagai "duplikat" (staging 5 Des: kelompok #355, #1541).
                att_label = att_label if (is_att and label_doc_kind == "Lampiran") else label_doc_kind
                is_att = True
            parent_id_key = None
            if is_att:
                parent_id_key = fallback_identity_key(doc_reg_type, doc_reg_number, doc_regulation_year)

            # Resolusi klasifikasi akses dokumen:
            # Aturan rapat 10 Nov 2026: setiap dokumen dengan document_role = draft_kajian
            # selalu disimpan access_classification = non_publik, apa pun nilai yang dikirim klien.
            # Dokumen corpus_eksisting tidak berubah (default: publik dari options).
            doc_role = options.document_role
            if (
                doc_role == PeranDokumen.draft_kajian
                or getattr(doc_role, "value", None) == "draft_kajian"
                or str(doc_role) == "draft_kajian"
            ):
                final_access_classification = KlasifikasiAkses.non_publik
            else:
                final_access_classification = options.access_classification or KlasifikasiAkses.publik
            options.access_classification = final_access_classification
            klasifikasi_diturunkan = None

            # Buat instance Document
            doc = Document(
                title=doc_title,
                regulation_number=doc_reg_number,
                regulation_type=doc_reg_type,
                release_date=doc_release_date,
                regulation_year=doc_regulation_year,
                bidang=doc_bidang,
                naming_format=options.naming_format,
                naming_separator=options.naming_separator,
                source_url=item.source_url.strip() if item.source_url else None,
                original_filename=item.filename[:255] if item.filename else None,
                file_path_pdf=rel_path,
                standardized_filename=std_filename,
                file_hash=fp.sha256,
                file_size_bytes=fp.size_bytes,
                access_classification=final_access_classification,
                document_role=options.document_role,
                status_keberlakuan=doc_status_keberlakuan,
                status_source=doc_status_source,
                processing_status=StatusPemrosesan.diterima,
                category_id=options.category_id,
                kategori_manual=options.category_id is not None,
                job_id=job.id,
                is_attachment=is_att,
                attachment_label=att_label if is_att else None,
                parent_identity_key=parent_id_key,
                pdf_terproteksi=pdf_info.terproteksi,
                page_count=pdf_info.jumlah_halaman,
                publik_disetujui_oleh=options.persetujuan_publik.get("disetujui_oleh") if options.persetujuan_publik else None,
                publik_disetujui_alasan=options.persetujuan_publik.get("alasan") if options.persetujuan_publik else None,
                publik_disetujui_pada=options.persetujuan_publik.get("pada") if options.persetujuan_publik else None,
            )
            self.db.add(doc)
            self.db.flush()

            # Catat audit log dalam transaksi yang sama (commit=False)
            tipe_dokumen = (
                doc.document_role.value
                if hasattr(doc.document_role, "value")
                else str(doc.document_role)
            )
            klasifikasi = (
                doc.access_classification.value
                if hasattr(doc.access_classification, "value")
                else str(doc.access_classification)
            )
            upload_detail = {
                "document_id": doc.id,
                "nama_berkas_asli": doc.original_filename,
                "nama_berkas_baku": doc.standardized_filename,
                "sha256": doc.file_hash,
                "ukuran_byte": doc.file_size_bytes,
                "jumlah_halaman": doc.page_count,
                "sumber": {
                    "jenis": job.job_type.value if hasattr(job.job_type, "value") else str(job.job_type),
                    "source_id": job.source_id,
                    "job_id": job.id,
                },
                "tipe_dokumen": tipe_dokumen,
                "klasifikasi": klasifikasi,
                "kategori_manual": doc.kategori_manual,
                "hasil": "baru",
            }
            if klasifikasi_diturunkan:
                upload_detail["klasifikasi_diturunkan"] = klasifikasi_diturunkan
            if options.persetujuan_publik:
                upload_detail["persetujuan_publik"] = {
                    "disetujui_oleh": doc.publik_disetujui_oleh,
                    "alasan": doc.publik_disetujui_alasan,
                    "pada": doc.publik_disetujui_pada.isoformat() if doc.publik_disetujui_pada else None,
                }
            record_audit(
                self.db,
                action=UPLOAD_DOCUMENT,
                user_id=actor_user_id,
                target_resource=f"document:{doc.id}",
                detail=upload_detail,
                ip_address=ip_address,
                commit=False,
            )

            if options.persetujuan_publik:
                record_audit(
                    self.db,
                    action=PUBLIKASI_DRAFT,
                    user_id=actor_user_id,
                    target_resource=f"document:{doc.id}",
                    detail={
                        "document_id": doc.id,
                        "disetujui_oleh": doc.publik_disetujui_oleh,
                        "alasan": doc.publik_disetujui_alasan,
                        "jalur": "unggah",
                    },
                    ip_address=ip_address,
                    commit=False,
                )

            self.db.commit()
            self.db.refresh(doc)

            # Penautan lampiran otomatis
            try:
                if doc.is_attachment:
                    link_attachment(self.db, doc)
                else:
                    link_pending_children(self.db, doc)
                self.db.commit()
            except Exception as att_exc:
                self.db.rollback()
                logger.exception("Galat penautan lampiran ingest dokumen ID %s: %s", doc.id, att_exc)

            # 7. Eksekusi Penempatan Folder KB otomatis (Langkah 3)
            placement_extra = {
                "placed": False,
                "reason": "metadata_belum_cukup",
                "category_path": None,
                "standardized_filename": doc.standardized_filename,
            }
            try:
                from app.services.category_service import CategoryService
                from app.services.placement_service import PlacementService
                cat_svc = CategoryService(self.db)
                place_svc = PlacementService(self.db, self.storage, cat_svc, settings)
                placement_res = place_svc.place(doc, actor_user_id=actor_user_id, ip_address=ip_address)
                placement_extra = {
                    "placed": placement_res.placed,
                    "reason": placement_res.reason,
                    "category_path": placement_res.category_path,
                    "standardized_filename": doc.standardized_filename,
                }
            except Exception as place_exc:
                logger.exception("Kesalahan saat penempatan berkas dokumen ID %s: %s", doc.id, place_exc)
                placement_extra = {
                    "placed": False,
                    "reason": f"gagal: {str(place_exc)}",
                    "category_path": None,
                    "standardized_filename": doc.standardized_filename,
                }

            return ItemResult(
                filename=item.filename,
                outcome=ItemOutcome.success,
                message="Dokumen berhasil disimpan ke database.",
                document_id=doc.id,
                file_hash=doc.file_hash,
                file_size_bytes=doc.file_size_bytes,
                extra={
                    "title": doc.title,
                    "regulation_number": doc.regulation_number,
                    "placement": placement_extra,
                    "peringatan": peringatan,
                },
            )

        except IntegrityError as integ_err:
            self.db.rollback()
            if rel_path:
                self.storage.delete(rel_path)

            # Race condition: cek ulang apakah dokumen duplikat baru masuk (aturan per peran/status sama)
            dup = self._cari_dokumen_hash_sama(fp)
            if dup:
                return self._tangani_duplikat(
                    job, item, options, dup, fp,
                    actor_user_id=actor_user_id,
                    ip_address=ip_address,
                    suppress_failure_hooks=suppress_failure_hooks,
                    race=True,
                )
            else:
                logger.exception("Kesalahan integritas DB pada ingest item '%s'", item.filename)
                result = ItemResult(
                    filename=item.filename,
                    outcome=ItemOutcome.failed,
                    message=f"Gagal memproses file: {str(integ_err)}",
                    reason_code="kesalahan_internal",
                )
                if not suppress_failure_hooks:
                    self._on_item_failed(job, item, result, options)
                return result

        except Exception as exc:
            self.db.rollback()
            if rel_path:
                self.storage.delete(rel_path)
            logger.exception("Kesalahan internal saat memproses ingest item '%s'", item.filename)
            result = ItemResult(
                filename=item.filename,
                outcome=ItemOutcome.failed,
                message=f"Gagal memproses file: {str(exc)}",
                reason_code="kesalahan_internal",
            )
            if not suppress_failure_hooks:
                self._on_item_failed(job, item, result, options)
            return result

    def ingest_batch(
        self,
        items: List[IngestItem],
        options: IngestOptions,
        *,
        job_type: JenisJobIngest = JenisJobIngest.unggah_manual,
        source_ref: Optional[str] = None,
        triggered_by: Optional[str] = None,
        actor_user_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> BatchResult:
        """
        Memproses batch beberapa berkas PDF sekaligus menggunakan satu JobIngest.
        """
        job = self.start_job(
            job_type=job_type,
            source_ref=source_ref,
            triggered_by=triggered_by,
        )

        results: List[ItemResult] = []
        for item in items:
            res = self.ingest_one(
                job=job,
                item=item,
                options=options,
                actor_user_id=actor_user_id,
                ip_address=ip_address,
            )
            results.append(res)

        self.finish_job(job, results)
        return BatchResult(job=job, results=results)


def get_ingest_service(
    db: Session = get_db,
    storage: StorageService = get_storage_service,
) -> IngestService:
    """Dependency helper."""
    return IngestService(db=db, storage=storage)
