"""
scripts/build_api_contract.py
Pembangkit Kontrak API HERO Backend Fase 1 (docs/api/KONTRAK-API-FASE1.md),
snapshot OpenAPI (docs/api/openapi-fase1.json), dan koleksi REST Client (docs/api/hero-fase1.http).

Semua contoh respons JSON diuji dan ditangkap langsung dari eksekusi nyata TestClient
terhadap database pengujian (hero_test).
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

# Pastikan root proyek masuk ke sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# Pastikan UTF-8 di Windows
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.config import settings
from app.database import get_db, seed_initial_categories
from app.main import app
from app.models.enums import (
    HasilTarik,
    JenisJobIngest,
    JenisKegagalan,
    JenisSumber,
    KlasifikasiAkses,
    PeranDokumen,
    StatusJobIngest,
    StatusKandidat,
    StatusKeberlakuan,
    StatusPemrosesan,
    StatusPindai,
    StatusTindakLanjut,
    TujuanTarik,
)
from app.models.scan_session import ScanSession
from app.models.scan_candidate import ScanCandidate
from app.services.scan_service import ScanService
from app.services.source_runner import SourceRunner

# Setup DB Test
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://hero_user:hero_password@127.0.0.1:5432/hero_test",
)
engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def make_pdf(text_content: str) -> bytes:
    content_bytes = text_content.encode("utf-8")
    length = len(content_bytes)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length " + str(length).encode("ascii") + b" >>\nstream\n"
        + content_bytes +
        b"\nendstream\nendobj\n"
        b"xref\n0 5\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"0000000206 00000 n \n"
        b"trailer\n<< /Size 5 /Root 1 0 R >>\n"
        b"startxref\n300\n%%EOF\n"
    )


def reset_test_db():
    """Mengosongkan seluruh tabel dan melakukan seeding kategori awal."""
    db = TestingSessionLocal()
    try:
        db.execute(text("""
            TRUNCATE TABLE 
                tanggapan_temuan,
                article_references,
                legal_references,
                articles,
                analysis_results,
                analysis_runs,
                document_relations,
                documents,
                ingest_failures,
                source_files,
                scan_candidates,
                scan_sessions,
                job_ingest,
                scraping_sources,
                audit_logs,
                users,
                categories
            RESTART IDENTITY CASCADE;
        """))
        db.commit()
        seed_initial_categories(db)
    finally:
        db.close()


def _neutralize_path(val: str) -> str:
    """Mengganti path absolut direktori proyek atau temp dengan representasi netral."""
    candidates = [
        (BASE_DIR, "<backend>"),
        (BASE_DIR.parent, "<project>"),
    ]
    try:
        for t in [tempfile.gettempdir(), "/tmp", "/var/tmp"]:
            if t:
                candidates.append((Path(t), "<tmp>"))
    except Exception:
        pass

    val_lower = val.lower()
    for dir_path, tag in candidates:
        if len(Path(dir_path).parts) <= 1:
            continue  # jangan pernah menetralkan root ("/" atau "C:\"), bisa merusak URL seperti /api/v1/...
        dir_win = str(dir_path)
        dir_posix = dir_path.as_posix()
        for prefix in (dir_win, dir_posix):
            prefix_clean = prefix.rstrip("/\\")
            prefix_lower = prefix_clean.lower()
            if val_lower == prefix_lower:
                return tag
            if val_lower.startswith(prefix_lower + "\\") or val_lower.startswith(prefix_lower + "/"):
                remainder = val[len(prefix_clean):].replace("\\", "/")
                return f"{tag}{remainder}"
    return val


def normalize_val(val: Any) -> Any:
    """Normalisasi tanggal dinamis, suffix berkas, dan path lokal agar idempoten pada setiap eksekusi."""
    if isinstance(val, str):
        # Match ISO timestamp pattern
        if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", val):
            return "2026-10-01T10:00:00Z"
        # Normalisasi suffix duplikasi berkas pada path
        if val.endswith(".pdf") and re.search(r"-\d+\.pdf$", val):
            val = re.sub(r"-\d+\.pdf$", ".pdf", val)
        return _neutralize_path(val)
    elif isinstance(val, dict):
        normalized_dict = {}
        for k, v in val.items():
            if k == "changed_fields" and isinstance(v, list):
                normalized_dict[k] = sorted(normalize_val(item) for item in v)
            else:
                normalized_dict[k] = normalize_val(v)
        return normalized_dict
    elif isinstance(val, list):
        return [normalize_val(item) for item in val]
    return val


def format_json_block(data: Any) -> str:
    norm = normalize_val(data)
    return "```json\n" + json.dumps(norm, indent=2, ensure_ascii=False) + "\n```"


def generate_enum_tables() -> str:
    """Membangkitkan tabel enum dari app/models/enums.py secara otomatis dengan penomoran urut."""
    enum_labels = {
        JenisSumber: {
            "title": "Jenis Sumber Dokumen (`JenisSumber`)",
            "key": "source_type",
            "labels": {
                JenisSumber.situs_web: ("Situs Web", "Situs eksternal (misal: JDIH ESDM) untuk perayapan berkas."),
                JenisSumber.folder_lokal: ("Folder Lokal", "Direktori penyimpanan lokal di peladen."),
                JenisSumber.onedrive_public: ("OneDrive Publik", "Tautan folder publik Microsoft OneDrive."),
            }
        },
        KlasifikasiAkses: {
            "title": "Klasifikasi Akses Dokumen (`KlasifikasiAkses`)",
            "key": "access_classification",
            "labels": {
                KlasifikasiAkses.publik: ("Publik", "Dapat diakses oleh publik tanpa batasan login."),
                KlasifikasiAkses.non_publik: ("Non-Publik", "Dokumen internal atau rahasia yang memerlukan autentikasi."),
            }
        },
        PeranDokumen: {
            "title": "Peran Dokumen (`PeranDokumen`)",
            "key": "document_role",
            "labels": {
                PeranDokumen.corpus_eksisting: ("Corpus Eksisting", "Dokumen regulasi induk/utama dalam basis pengetahuan."),
                PeranDokumen.draft_kajian: ("Draft Kajian", "Dokumen pendukung atau draft rancangan kajian regulasi."),
            }
        },
        StatusPindai: {
            "title": "Status Sesi Pemindaian (`StatusPindai`)",
            "key": "status",
            "labels": {
                StatusPindai.antrian: ("Dalam Antrian", "Sesi pemindaian baru dibuat dan menunggu worker."),
                StatusPindai.memindai: ("Sedang Memindai", "Crawler sedang merambati halaman dan mengumpulkan tautan."),
                StatusPindai.siap_dipilih: ("Siap Dipilih", "Pemindaian selesai, pengguna dapat memilih berkas."),
                StatusPindai.menarik: ("Sedang Menarik", "Worker sedang mengunduh berkas terpilih."),
                StatusPindai.selesai: ("Selesai", "Seluruh proses pemindaian dan penarikan telah rampung."),
                StatusPindai.gagal: ("Gagal", "Pemindaian atau penarikan mengalami kesalahan fatal."),
                StatusPindai.dibatalkan: ("Dibatalkan", "Sesi dibatalkan atas permintaan pengguna."),
            }
        },
        StatusKandidat: {
            "title": "Status Kecocokan Kandidat (`StatusKandidat`)",
            "key": "match_status",
            "labels": {
                StatusKandidat.baru: ("Baru", "Berkas belum pernah ada di sistem HERO (default dicentang)."),
                StatusKandidat.sudah_ada: ("Sudah Ada", "Berkas persis sama sudah ada di Knowledge Base (tidak dapat ditarik ulang)."),
                StatusKandidat.mungkin_ada: ("Mungkin Ada", "Nama berkas mirip atau hash belum pasti (memerlukan tinjauan)."),
            }
        },
        TujuanTarik: {
            "title": "Tujuan Penarikan Berkas (`TujuanTarik`)",
            "key": "destination",
            "labels": {
                TujuanTarik.knowledge_base: ("Knowledge Base", "Dimasukkan ke basis pengetahuan HERO dan diekstrak metadata/pasal."),
                TujuanTarik.unduh_folder: ("Unduh Folder (ZIP)", "Hanya diunduh sebagai berkas terkompresi ZIP tanpa diekstrak ke KB."),
            }
        },
        HasilTarik: {
            "title": "Hasil Penarikan Berkas (`HasilTarik`)",
            "key": "pull_outcome",
            "labels": {
                HasilTarik.berhasil: ("Berhasil", "Berkas berhasil diunduh dan disimpan."),
                HasilTarik.duplikat: ("Duplikat", "Berkas terdeteksi duplikat saat ingest."),
                HasilTarik.gagal: ("Gagal", "Gagal mengunduh atau validasi format gagal."),
                HasilTarik.diunduh: ("Diunduh", "Tersimpan di direktori ekspor untuk ZIP."),
            }
        },
        StatusPemrosesan: {
            "title": "Status Pemrosesan Dokumen KB (`StatusPemrosesan`)",
            "key": "processing_status",
            "labels": {
                StatusPemrosesan.diterima: ("Diterima", "Berkas PDF diterima di sistem, belum diproses."),
                StatusPemrosesan.diproses: ("Diproses", "Teks dan layout sedang diekstrak oleh worker."),
                StatusPemrosesan.perlu_koreksi: ("Perlu Koreksi", "Dokumen membutuhkan verifikasi/koreksi metadata manual oleh kurator."),
                StatusPemrosesan.terindeks: ("Terindeks", "Teks dan metadata telah terindeks untuk pencarian."),
                StatusPemrosesan.gagal: ("Gagal", "Gagal memproses dokumen pada salah satu tahapan pipeline."),
                StatusPemrosesan.ditolak: ("Ditolak", "Dokumen ditolak karena tidak memenuhi kriteria regulasi."),
            }
        },
        StatusKeberlakuan: {
            "title": "Status Keberlakuan Regulasi (`StatusKeberlakuan`)",
            "key": "status_keberlakuan",
            "labels": {
                StatusKeberlakuan.berlaku: ("Berlaku", "Peraturan sedang berlaku aktif."),
                StatusKeberlakuan.diubah: ("Diubah", "Sebagian ketentuan peraturan telah diubah."),
                StatusKeberlakuan.dicabut: ("Dicabut", "Peraturan telah dicabut seluruhnya oleh regulasi baru."),
                StatusKeberlakuan.tidak_diketahui: ("Tidak Diketahui", "Status keberlakuan belum dapat dipastikan."),
                StatusKeberlakuan.belum_berlaku: ("Belum Berlaku", "Peraturan telah disahkan tetapi tanggal berlakunya belum tiba."),
            }
        },
        JenisKegagalan: {
            "title": "Kategori Kegagalan Ingest (`JenisKegagalan`)",
            "key": "failure_type",
            "labels": {
                JenisKegagalan.format_tidak_didukung: ("Format Tidak Didukung", "Berkas rusak, terenkripsi, atau bukan PDF valid."),
                JenisKegagalan.duplikat: ("Duplikat", "Berkas terdeteksi sebagai duplikat."),
                JenisKegagalan.ekstraksi_gagal: ("Ekstraksi Gagal", "Gagal mengekstrak teks dari berkas."),
                JenisKegagalan.ocr_gagal: ("OCR Gagal", "Gagal menjalankan OCR pada berkas hasil pemindaian."),
                JenisKegagalan.metadata_tidak_lengkap: ("Metadata Tidak Lengkap", "Metadata wajib tidak berhasil diperoleh."),
                JenisKegagalan.sumber_tidak_dapat_diakses: ("Sumber Tidak Dapat Diakses", "Koneksi timeout, 404, atau 403 saat mengunduh sumber."),
                JenisKegagalan.kesalahan_internal: ("Kesalahan Internal", "Kesalahan internal lainnya pada sistem."),
            }
        },
        StatusTindakLanjut: {
            "title": "Status Tindak Lanjut Kegagalan (`StatusTindakLanjut`)",
            "key": "follow_up_status",
            "labels": {
                StatusTindakLanjut.belum_ditangani: ("Belum Ditangani", "Kegagalan baru tercatat dan belum ditangani."),
                StatusTindakLanjut.diproses_ulang: ("Diproses Ulang", "Proses retry sedang berjalan."),
                StatusTindakLanjut.diabaikan: ("Diabaikan", "Kurator memutuskan untuk mengabaikan kegagalan ini."),
            }
        },
        JenisJobIngest: {
            "title": "Jenis Tugas Ingest (`JenisJobIngest`)",
            "key": "job_type",
            "labels": {
                JenisJobIngest.scraping: ("Scraping / Pull", "Penarikan berkas dari pemindaian situs web."),
                JenisJobIngest.unggah_manual: ("Unggah Manual", "Unggah berkas langsung melalui antarmuka web."),
                JenisJobIngest.sinkron_folder: ("Sinkronisasi Folder", "Pemindaian folder lokal atau OneDrive."),
            }
        },
        StatusJobIngest: {
            "title": "Status Tugas Ingest (`StatusJobIngest`)",
            "key": "job_status",
            "labels": {
                StatusJobIngest.antrian: ("Antrian", "Tugas telah dijadwalkan."),
                StatusJobIngest.berjalan: ("Berjalan", "Tugas sedang aktif diproses."),
                StatusJobIngest.selesai: ("Selesai", "Tugas telah selesai dengan sukses."),
                StatusJobIngest.gagal: ("Gagal", "Tugas berhenti karena kesalahan fatal."),
            }
        },
    }

    md_out = []
    for idx, (enum_cls, info) in enumerate(enum_labels.items(), start=1):
        md_out.append(f"### 12.{idx} {info['title']}\n")
        md_out.append(f"Field respons/parameter: `{info['key']}`\n")
        md_out.append("| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |")
        md_out.append("|---|---|---|")
        for member in enum_cls:
            val = member.value
            label, desc = info["labels"].get(member, (val, "-"))
            md_out.append(f"| `{val}` | **{label}** | {desc} |")
        md_out.append("\n")

    return "\n".join(md_out)


def run_contract_builder(output_dir: Path | None = None):
    target_dir = Path(output_dir) if output_dir else (BASE_DIR / "docs" / "api")
    print(f"Memulai build API Contract HERO Backend ke: {target_dir}...")
    reset_test_db()

    # Setup override SessionLocal & client
    app.dependency_overrides[get_db] = lambda: TestingSessionLocal()
    client = TestClient(app)

    # Dictionary penampung blok JSON nyata
    auto_blocks: Dict[str, str] = {}

    def capture(block_name: str, response: Any, expect: int = 200) -> None:
        """Helper wajib untuk menangkap JSON respons nyata dan memvalidasi status HTTP."""
        if response.status_code != expect:
            raise RuntimeError(
                f"[BUILD ERROR] Blok '{block_name}' gagal! "
                f"Diharapkan status code {expect}, tetapi menerima {response.status_code}. "
                f"Detail: {response.text}"
            )
        auto_blocks[block_name] = format_json_block(response.json())

    with patch.object(ScanService, "execute_scan", return_value=None), \
         patch.object(ScanService, "execute_pull", return_value=None), \
         patch.object(SourceRunner, "execute", return_value=None):

        # ==================== SEKSI 1: KONVENSI UMUM ====================
        # 404 App Error
        r_404 = client.get("/api/v1/documents/999999")
        capture("error_404_sample", r_404, expect=404)

        # 422 Validation Error
        r_422 = client.post("/api/v1/naming/preview", json={"naming_format": ["nama", "warna_invalid"]})
        capture("error_422_sample", r_422, expect=422)

        # ==================== SEKSI 2: TAMBAH SUMBER ====================
        # Tambah Sumber Situs Web (Contoh JDIH ESDM yang divalidasi)
        payload_src_web = {
            "name": "JDIH ESDM",
            "url": "https://jdih.esdm.go.id",
            "source_type": "situs_web",
            "crawl_depth": 2,
            "default_access_classification": "publik",
            "default_document_role": "corpus_eksisting",
            "default_naming_format": ["nomor", "nama", "tahun"],
            "default_naming_separator": " ",
            "is_active": True,
        }
        r_src_web = client.post("/api/v1/scraping-sources/", json=payload_src_web)
        capture("source_create_web_response", r_src_web, expect=201)
        src_web_id = r_src_web.json()["id"]
        auto_blocks["source_create_web_request"] = format_json_block(payload_src_web)

        # Tambah Sumber Folder Lokal
        allowed_roots = [r.strip() for r in settings.local_source_roots.split(";") if r.strip()]
        folder_path = allowed_roots[0] if allowed_roots else "C:\\Users\\IBUCOMP\\Downloads\\hero-backend\\sources"
        os.makedirs(folder_path, exist_ok=True)
        payload_src_local = {
            "name": "Folder Regulasi Lokal Perbankan",
            "url": folder_path,
            "source_type": "folder_lokal",
            "recursive": True,
            "default_access_classification": "non_publik",
            "default_document_role": "corpus_eksisting",
            "default_naming_format": ["nama", "tahun", "bidang"],
            "default_naming_separator": "_",
            "is_active": True,
        }
        r_src_local = client.post("/api/v1/scraping-sources/", json=payload_src_local)
        capture("source_create_local_response", r_src_local, expect=201)
        src_local_id = r_src_local.json()["id"]

        # List Sumber
        r_src_list = client.get("/api/v1/scraping-sources/")
        capture("source_list_response", r_src_list, expect=200)

        # ==================== SEKSI 3: SCAN & KANDIDAT ====================
        # Buat Sesi Scan
        payload_scan = {"source_id": src_web_id, "crawl_depth": 1, "max_pages": 10}
        r_scan_init = client.post("/api/v1/scans/", json=payload_scan)
        capture("scan_create_response", r_scan_init, expect=202)
        scan_id = r_scan_init.json().get("scan_id") or r_scan_init.json().get("id")
        auto_blocks["scan_create_request"] = format_json_block(payload_scan)

        # Seed Scan Candidate & Sesi siap_dipilih untuk menyimulasikan hasil perayapan crawler async
        db = TestingSessionLocal()
        try:
            scan_sess = db.query(ScanSession).filter(ScanSession.id == scan_id).first()
            scan_sess.status = StatusPindai.siap_dipilih
            scan_sess.pages_visited = 5
            scan_sess.candidates_total = 2

            import hashlib
            c1 = ScanCandidate(
                scan_id=scan_id,
                url="https://jdih.esdm.go.id/docs/Permen_ESDM_16_2026.pdf",
                url_hash=hashlib.sha256("https://jdih.esdm.go.id/docs/Permen_ESDM_16_2026.pdf".encode()).hexdigest(),
                filename="Permen_ESDM_16_2026.pdf",
                size_bytes=1048576,
                depth=1,
                match_status=StatusKandidat.baru,
                selected=True,
            )
            c2 = ScanCandidate(
                scan_id=scan_id,
                url="https://jdih.esdm.go.id/docs/Kepmen_05_2025.pdf",
                url_hash=hashlib.sha256("https://jdih.esdm.go.id/docs/Kepmen_05_2025.pdf".encode()).hexdigest(),
                filename="Kepmen_05_2025.pdf",
                size_bytes=524288,
                depth=1,
                match_status=StatusKandidat.sudah_ada,
                match_reason="url_sama",
                selected=False,
            )
            db.add_all([c1, c2])
            db.commit()
            c1_id = c1.id
        finally:
            db.close()

        # Detail Sesi Scan
        r_scan_detail = client.get(f"/api/v1/scans/{scan_id}")
        capture("scan_detail_response", r_scan_detail, expect=200)

        # Daftar Kandidat
        r_cand_list = client.get(f"/api/v1/scans/{scan_id}/candidates")
        capture("scan_candidates_response", r_cand_list, expect=200)

        # Update Selection (Centang)
        payload_select = {"action": "set", "candidate_ids": [c1_id], "selected": True}
        r_select = client.patch(f"/api/v1/scans/{scan_id}/selection", json=payload_select)
        capture("scan_selection_response", r_select, expect=200)

        # ==================== SEKSI 4: PILIH FORMAT NAMA ====================
        # GET /naming/components
        r_comp = client.get("/api/v1/naming/components")
        capture("naming_components_response", r_comp, expect=200)

        # POST /naming/preview (Default sample)
        payload_preview_default = {
            "naming_format": ["nama", "jenis", "tahun"],
            "naming_separator": " ",
        }
        r_prev_def = client.post("/api/v1/naming/preview", json=payload_preview_default)
        capture("naming_preview_default_response", r_prev_def, expect=200)

        # POST /naming/preview (Custom sample)
        payload_preview_custom = {
            "naming_format": ["nomor", "nama", "tahun", "bidang"],
            "naming_separator": "_",
            "sample": {
                "title": "Kesehatan Bank Perkreditan Rakyat",
                "regulation_number": "POJK 12/POJK.03/2025",
                "release_date": "2025-06-15",
                "bidang": "Perbankan",
            },
        }
        r_prev_cust = client.post("/api/v1/naming/preview", json=payload_preview_custom)
        capture("naming_preview_custom_response", r_prev_cust, expect=200)

        # ==================== SEKSI 5: TARIK HASIL SCAN ====================
        # POST /scans/{id}/pull (knowledge_base async)
        payload_pull_kb = {
            "destination": "knowledge_base",
            "naming_format": ["nama", "tahun", "bidang"],
            "naming_separator": "_",
        }
        r_pull_kb = client.post(f"/api/v1/scans/{scan_id}/pull", json=payload_pull_kb)
        capture("scan_pull_kb_response", r_pull_kb, expect=202)

        # POST /scans/{id}/pull (unduh_folder ZIP)
        # Ubah status sesi ke siap_dipilih kembali untuk contoh kedua
        db = TestingSessionLocal()
        try:
            scan_sess = db.query(ScanSession).filter(ScanSession.id == scan_id).first()
            scan_sess.status = StatusPindai.siap_dipilih
            db.commit()
        finally:
            db.close()

        payload_pull_zip = {
            "destination": "unduh_folder",
            "naming_format": ["nama", "tahun"],
            "naming_separator": " ",
        }
        r_pull_zip = client.post(f"/api/v1/scans/{scan_id}/pull", json=payload_pull_zip)
        capture("scan_pull_zip_response", r_pull_zip, expect=202)

        # ==================== SEKSI 6: UNGGAH MANUAL & SINKRONISASI ====================
        # POST /ingest/upload-pdf (Alur murni API)
        pdf_sample = make_pdf(
            "Peraturan Otoritas Jasa Keuangan tentang Penyelenggaraan Usaha Bank Umum. "
            "BAB I KETENTUAN UMUM Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank konvensional dan syariah. "
            "BAB II MODAL INTI Pasal 2: Modal inti minimum bagi Bank Umum ditetapkan sebesar Rp3.000.000.000.000 (tiga triliun rupiah)."
        )
        files = [("files", ("POJK 10 Tahun 2026 Bank Umum.pdf", pdf_sample, "application/pdf"))]
        form_data = {
            "access_classification": "publik",
            "document_role": "corpus_eksisting",
            "naming_format": "nama,jenis,tahun,bidang",
            "naming_separator": "_",
            "bidang": "Perbankan",
        }
        r_upload = client.post("/api/v1/ingest/upload-pdf", files=files, data=form_data)
        capture("upload_pdf_response", r_upload, expect=200)
        uploaded_doc_id = r_upload.json()["details"][0]["document_id"]

        # POST /scraping-sources/{id}/run
        payload_run_source = {
            "naming_format": ["nama", "tahun", "bidang"],
            "naming_separator": "-",
        }
        r_run_src = client.post(f"/api/v1/scraping-sources/{src_local_id}/run", json=payload_run_source)
        capture("source_run_response", r_run_src, expect=202)

        # GET /scraping-sources/{id}/files
        r_src_files = client.get(f"/api/v1/scraping-sources/{src_local_id}/files")
        capture("source_files_response", r_src_files, expect=200)

        # ==================== SEKSI 7 & 8: PIPELINE EKSTRAKSI, KNOWLEDGE BASE, DETAIL & TEKS ====================
        # Jalankan pipeline ekstraksi murni lewat HTTP API internal
        headers_internal = {"X-Internal-API-Key": settings.internal_api_key}
        payload_extraction = {
            "title": "Penyelenggaraan Usaha Bank Umum",
            "regulation_number": "POJK 10/POJK.03/2026",
            "regulation_type": "Peraturan Otoritas Jasa Keuangan",
            "release_date": "2026-03-15",
            "bidang": "Perbankan",
            "extraction_method": "teks_langsung",
            "full_text": (
                "Peraturan Otoritas Jasa Keuangan tentang Penyelenggaraan Usaha Bank Umum. "
                "BAB I KETENTUAN UMUM Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank konvensional dan syariah. "
                "BAB II MODAL INTI Pasal 2: Modal inti minimum bagi Bank Umum ditetapkan sebesar Rp3.000.000.000.000 (tiga triliun rupiah)."
            ),
            "confidence": {
                "title": 0.98,
                "regulation_number": 0.96,
                "regulation_type": 0.95,
                "release_date": 0.90,
                "bidang": 0.92,
            },
        }
        r_ext = client.patch(
            f"/api/v1/internal/documents/{uploaded_doc_id}/extraction?force=true",
            headers=headers_internal,
            json=payload_extraction,
        )
        if r_ext.status_code != 200:
            raise RuntimeError(f"Gagal ekstraksi dokumen {uploaded_doc_id}: {r_ext.text}")

        # Insert pasal secara murni lewat HTTP API internal
        payload_articles = {
            "articles": [
                {
                    "document_id": uploaded_doc_id,
                    "level": "pasal",
                    "chapter_title": "BAB I KETENTUAN UMUM",
                    "article_number": "Pasal 1",
                    "content_text": "Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank yang melaksanakan kegiatan usaha secara konvensional dan atau berdasarkan prinsip syariah yang dalam kegiatannya memberikan jasa dalam lalu lintas pembayaran.",
                    "order_index": 1,
                },
                {
                    "document_id": uploaded_doc_id,
                    "level": "pasal",
                    "chapter_title": "BAB II MODAL INTI",
                    "article_number": "Pasal 2",
                    "content_text": "Modal inti minimum bagi Bank Umum ditetapkan paling sedikit sebesar Rp3.000.000.000.000 (tiga triliun rupiah) yang wajib dipenuhi oleh setiap entitas perbankan.",
                    "order_index": 2,
                },
            ]
        }
        r_bulk_art = client.post(
            "/api/v1/internal/articles",
            headers=headers_internal,
            json=payload_articles,
        )
        if r_bulk_art.status_code != 200:
            raise RuntimeError(f"Gagal bulk insert articles: {r_bulk_art.text}")

        # GET /documents/ (Daftar & Filter tanpa parameter q)
        r_docs_list = client.get("/api/v1/documents/?bidang=Perbankan&skip=0&limit=10")
        capture("documents_list_response", r_docs_list, expect=200)

        # GET /documents/ (Pencarian Full-Text Frasa & Highlight dengan parameter q)
        r_docs_search = client.get("/api/v1/documents/?q=modal+inti&bidang=Perbankan")
        capture("documents_search_response", r_docs_search, expect=200)

        # GET /documents/{id}
        r_doc_detail = client.get(f"/api/v1/documents/{uploaded_doc_id}")
        capture("document_detail_response", r_doc_detail, expect=200)

        # GET /documents/{id}/text
        r_doc_text = client.get(f"/api/v1/documents/{uploaded_doc_id}/text?offset=0&limit=20000")
        capture("document_text_response", r_doc_text, expect=200)

        # ==================== SEKSI 9: KOREKSI METADATA & ANTREAN GAGAL ====================
        # PATCH /documents/{id}/metadata
        payload_meta_update = {
            "title": "Penyelenggaraan Usaha Bank Umum Terkoreksi",
            "regulation_number": "POJK 10/POJK.03/2026",
            "bidang": "Perbankan",
            "status_keberlakuan": "berlaku",
        }
        r_patch_meta = client.patch(f"/api/v1/documents/{uploaded_doc_id}/metadata", json=payload_meta_update)
        capture("document_patch_metadata_response", r_patch_meta, expect=200)

        # Unggah PDF corrupt lewat API untuk membuat baris kegagalan nyata di tabel ingest_failures
        bad_pdf = [("files", ("Peraturan_Rusak_2026.pdf", b"INVALID_CORRUPT_HEADER_XYZ", "application/pdf"))]
        r_bad_upload = client.post(
            "/api/v1/ingest/upload-pdf",
            files=bad_pdf,
            data={"access_classification": "publik", "document_role": "corpus_eksisting"},
        )
        if r_bad_upload.status_code != 200:
            raise RuntimeError(f"Gagal membuat failure row via bad upload: {r_bad_upload.text}")

        # Buat failure retryable lewat pelaporan error ekstraksi via API internal
        pdf_retryable = make_pdf("Konten regulasi ekstraksi retryable.")
        r_retry_upload = client.post(
            "/api/v1/ingest/upload-pdf",
            files=[("files", ("Regulasi_Retry_2026.pdf", pdf_retryable, "application/pdf"))],
            data={"access_classification": "publik", "document_role": "corpus_eksisting"},
        )
        retry_doc_id = r_retry_upload.json()["details"][0]["document_id"]
        client.patch(
            f"/api/v1/internal/documents/{retry_doc_id}/extraction?force=true",
            headers=headers_internal,
            json={"error": {"code": "ocr_timeout", "message": "Proses OCR timeout saat ekstraksi berkas."}},
        )

        # GET /ingest/failures
        r_failures = client.get("/api/v1/ingest/failures")
        capture("failures_list_response", r_failures, expect=200)

        fail_items = r_failures.json().get("items", [])
        fail_id = fail_items[0]["id"] if fail_items else 1

        # Temukan failure yang retryable untuk contoh retry
        retryable_fail = next((f for f in fail_items if f.get("is_retryable")), fail_items[0] if fail_items else None)
        retryable_fail_id = retryable_fail["id"] if retryable_fail else fail_id

        # POST /ingest/failures/{id}/retry
        r_retry = client.post(f"/api/v1/ingest/failures/{retryable_fail_id}/retry")
        capture("failure_retry_response", r_retry, expect=200)

        # PATCH /ingest/failures/{id} (Abaikan)
        payload_ignore = {
            "follow_up_status": "diabaikan",
            "handling_note": "Abaikan berkas corrupt hasil pengujian.",
        }
        r_ignore = client.patch(f"/api/v1/ingest/failures/{fail_id}", json=payload_ignore)
        capture("failure_ignore_response", r_ignore, expect=200)

        # ==================== SEKSI 10: DASHBOARD ====================
        # GET /dashboard/summary
        r_dash = client.get("/api/v1/dashboard/summary")
        capture("dashboard_summary_response", r_dash, expect=200)

        # ==================== SEKSI 11: ENUM TABLES ====================
        auto_blocks["enum_tables"] = generate_enum_tables()

    # Generate Dokumen Kontrak Lengkap
    build_markdown_contract(auto_blocks, output_dir=target_dir)
    build_openapi_snapshot(output_dir=target_dir)
    build_http_requests(output_dir=target_dir)
    print("Pembuatan kontrak API selesai!")


def build_markdown_contract(blocks: Dict[str, str], output_dir: Path | None = None):
    target_dir = Path(output_dir) if output_dir else (BASE_DIR / "docs" / "api")
    contract_path = target_dir / "KONTRAK-API-FASE1.md"
    max_upload_mb = settings.max_upload_bytes // (1024 * 1024)

    template_path = contract_path if contract_path.exists() else (BASE_DIR / "docs" / "api" / "KONTRAK-API-FASE1.md")
    if template_path.exists():
        existing_content = template_path.read_text(encoding="utf-8")
        updated_content = existing_content
        for key, value in blocks.items():
            pattern = re.compile(
                rf"(<!-- AUTO:{re.escape(key)} -->).*?(<!-- /AUTO:{re.escape(key)} -->)",
                re.DOTALL,
            )
            updated_content = pattern.sub(
                lambda m, v=value: f"{m.group(1)}\n{v}\n{m.group(2)}",
                updated_content,
            )
        contract_path.parent.mkdir(parents=True, exist_ok=True)
        contract_path.write_text(updated_content, encoding="utf-8")
        print(f"Kontrak API berhasil diperbarui (blok AUTO) ke: {contract_path}")
        return

    doc_content = f"""# KONTRAK API HERO BACKEND — FASE 1 (MVP)

> **Untuk Tim Frontend**  
> **Status:** DRAF v0.9 — untuk disepakati Tim Frontend & Tim Backend (rapat internal 1 Okt 2026)  
> **Basis Implementasi:** FastAPI · PostgreSQL 15.4 · SQLAlchemy 2.x  
> **Artefak Pendamping:**
> - [Koleksi Request Siap Eksekusi (REST Client / VS Code)](hero-fase1.http)
> - [Snapshot Skema OpenAPI JSON untuk Type Generator](openapi-fase1.json)
> - [Catatan Perubahan Frontend Step 9](frontend-changes-step9.md)

### Tabel Persetujuan

| Nama / Peran | Tanggal | Catatan |
|---|---|---|
| Frontend Lead | - | Belum ditandatangani |
| Backend Lead / PM | - | Belum ditandatangani |

---

## DAFTAR ISI

1. [Konvensi Umum & Pola Komunikasi](#1-konvensi-umum--pola-komunikasi)
2. [Alur 1: Tambah & Kelola Sumber Dokumen](#2-alur-1-tambah--kelola-sumber-dokumen)
3. [Alur 2: Pemindaian Situs Web, Seleksi & Centang Kandidat](#3-alur-2-pemindaian-situs-web-seleksi--centang-kandidat)
4. [Alur 3: Pemilihan Format Penamaan Berkas Dinamis](#4-alur-3-pemilihan-format-penamaan-berkas-dinamis)
5. [Alur 4: Penarikan Berkas (Knowledge Base & Unduh ZIP)](#5-alur-4-penarikan-berkas-knowledge-base--unduh-zip)
6. [Alur 5: Unggah Berkas Manual & Sinkronisasi Folder Lokal](#6-alur-5-unggah-berkas-manual--sinkronisasi-folder-lokal)
7. [Alur 6: Eksplorasi Knowledge Base & Pencarian Regulasi](#7-alur-6-eksplorasi-knowledge-base--pencarian-regulasi)
8. [Alur 7: Detail Dokumen, Pembaca Teks & Penampil PDF](#8-alur-7-detail-dokumen-pembaca-teks--penampil-pdf)
9. [Alur 8: Kurasi & Koreksi Metadata serta Antrean Penanganan Gagal](#9-alur-8-kurasi--koreksi-metadata-serta-antrean-penanganan-gagal)
10. [Alur 9: Dashboard Ringkasan Eksekutif](#10-alur-9-dashboard-ringkasan-eksekutif)
11. [Gerbang Analisa (`/api/v1/ml/*`)](#11-gerbang-analisa-apiv1ml)
12. [Tabel Referensi Enum & Label Bahasa Indonesia](#12-tabel-referensi-enum--label-bahasa-indonesia)
13. [Daftar Kode Galat HTTP & Penanganan di UI](#13-daftar-kode-galat-http--penanganan-di-ui)
14. [Catatan & Pertanyaan untuk Frontend](#14-catatan--pertanyaan-untuk-frontend)

---

## 1. KONVENSI UMUM & POLA KOMUNIKASI

### 1.1 Base URL & Prefix
- **Lokal (Pengembangan):** `http://localhost:8000` (atau `NEXT_PUBLIC_API_URL`)
- **Prefix Endpoint:** Semua rute API diawali dengan `/api/v1`.

### 1.2 Format Waktu & Paginasi
- **Format Tanggal:** ISO 8601 UTC (contoh: `2026-10-01T10:00:00Z`).
- **Paginasi Standar:** Menggunakan query parameter `skip` (offset, default `0`) dan `limit` (ukuran halaman, default `20` atau `50`).
- **Struktur Respons Daftar:**
  ```json
  {{
    "total": 100,
    "items": [ ... ],
    "skip": 0,
    "limit": 20
  }}
  ```

### 1.3 Dua Bentuk Format Galat (Error Response)
Frontend wajib menangani **2 format error**:

1. **Galat Logika Bisnis / HTTP 4xx (dari Backend Application):**
   ```json
   {{
     "detail": "Pesan galat dalam bahasa Indonesia yang ramah pengguna."
   }}
   ```
   *Contoh Riil 404 (Dokumen tidak ditemukan):*
<!-- AUTO:error_404_sample -->
{blocks['error_404_sample']}
<!-- /AUTO:error_404_sample -->

2. **Galat Validasi Schema (HTTP 422 dari FastAPI/Pydantic):**
   ```json
   {{
     "detail": [
       {{
         "loc": ["body", "naming_format", 1],
         "msg": "Komponen naming_format tidak valid: 'warna_invalid'. Komponen yang didukung: 'nama', 'nomor', 'tahun', 'jenis', 'bidang'.",
         "type": "value_error"
       }}
     ]
   }}
   ```
   *Contoh Riil 422:*
<!-- AUTO:error_422_sample -->
{blocks['error_422_sample']}
<!-- /AUTO:error_422_sample -->

### 1.4 Status Autentikasi, CORS & Dukungan Integrasi Frontend
- **`AUTH_ENABLED=false` (Default Fase 1):** Header `Authorization: Bearer <token>` **tidak wajib** disertakan pada seluruh endpoint publik/operasional.
- **CORS & Port Frontend yang Didukung:**
  - Vite React frontend: port `5173` (`http://localhost:5173`, `http://127.0.0.1:5173`) dengan base path `/hero/`.
  - Next.js / dev server alternatif: port `3000` (`http://localhost:3000`, `http://127.0.0.1:3000`).
  - Didefinisikan via `CORS_ORIGINS` di `.env` (contoh: `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000`).
- **Exposed Headers:** Backend mengekspos `Access-Control-Expose-Headers: Content-Disposition, Content-Length` agar client browser/JavaScript lintas-origin dapat membaca nama berkas asli dan ukuran berkas.
- **Cara Membaca Nama Berkas dari Header di Frontend:**
  Header `Content-Disposition` menyertakan parameter `filename*=UTF-8''<percent-encoded>` (RFC 5987) untuk mendukung karakter non-ASCII dan spasi secara aman, disertai fallback `filename="<ascii>"`.
  Contoh pembacaan di frontend (TypeScript/JavaScript):
  ```ts
  const disposition = response.headers.get("content-disposition") || "";
  let filename = "dokumen.pdf";
  const starMatch = disposition.match(/filename\\*=UTF-8''([^;\\s]+)/i);
  if (starMatch) {{
    filename = decodeURIComponent(starMatch[1]);
  }} else {{
    const regularMatch = disposition.match(/filename="?([^";]+)"?/i);
    if (regularMatch) {{
      filename = regularMatch[1];
    }}
  }}
  ```

### 1.5 Pola Operasi Panjang (Long-Running Operations)
Operasi penarikan berkas (`/pull`) dan pemindaian situs (`/scans/`) menggunakan pola polling:
1. Frontend mengirim request dengan query `wait=false` (default).
2. Backend merespons langsung dengan status `202 Accepted` (atau `200 OK`) berisi `job_id` atau `scan_id`.
3. Frontend melakukan polling `GET /api/v1/scans/{{id}}` atau `GET /api/v1/ingest/jobs/{{job_id}}` setiap 2 detik hingga mencapai **status final**: `selesai`, `gagal`, atau `dibatalkan`.

---

## 2. ALUR 1: TAMBAH & KELOLA SUMBER DOKUMEN

Mendukung pendaftaran situs web dan folder lokal sebagai sumber regulasi.

> [!NOTE]
> Contoh URL menggunakan `https://jdih.esdm.go.id` yang telah divalidasi dengan crawler standar (`SimpleHttpCrawler`). Dukungan untuk situs berbasis SPA (seperti JDIH OJK) dan integrasi Microsoft OneDrive sedang dikerjakan pada isu terpisah (#88, #30).

### 2.1 Tambah Sumber Situs Web
- **Method & Path:** `POST /api/v1/scraping-sources/`
- **Request Body:**
<!-- AUTO:source_create_web_request -->
{blocks['source_create_web_request']}
<!-- /AUTO:source_create_web_request -->
- **Respons (201 Created):**
<!-- AUTO:source_create_web_response -->
{blocks['source_create_web_response']}
<!-- /AUTO:source_create_web_response -->

### 2.2 Tambah Sumber Folder Lokal
- **Method & Path:** `POST /api/v1/scraping-sources/`
- **Respons (201 Created):**
<!-- AUTO:source_create_local_response -->
{blocks['source_create_local_response']}
<!-- /AUTO:source_create_local_response -->

### 2.3 Daftar Sumber Dokumen
- **Method & Path:** `GET /api/v1/scraping-sources/`
- **Respons (200 OK):**
<!-- AUTO:source_list_response -->
{blocks['source_list_response']}
<!-- /AUTO:source_list_response -->

---

## 3. ALUR 2: PEMINDAIAN SITUS WEB, SELEKSI & CENTANG KANDIDAT

### 3.1 Memulai Sesi Pemindaian
- **Method & Path:** `POST /api/v1/scans/`
- **Request Body:**
<!-- AUTO:scan_create_request -->
{blocks['scan_create_request']}
<!-- /AUTO:scan_create_request -->
- **Respons (202 Accepted):**
<!-- AUTO:scan_create_response -->
{blocks['scan_create_response']}
<!-- /AUTO:scan_create_response -->

### 3.2 Memeriksa Detail & Status Sesi Pemindaian
- **Method & Path:** `GET /api/v1/scans/{{scan_id}}`
- **Respons (200 OK):**
<!-- AUTO:scan_detail_response -->
{blocks['scan_detail_response']}
<!-- /AUTO:scan_detail_response -->

### 3.3 Mengambil Daftar Kandidat Berkas
- **Method & Path:** `GET /api/v1/scans/{{scan_id}}/candidates`
- **Query Params:** `match_status` (`baru`, `sudah_ada`, `mungkin_ada`), `selected` (`true`, `false`).
- **Respons (200 OK):**
<!-- AUTO:scan_candidates_response -->
{blocks['scan_candidates_response']}
<!-- /AUTO:scan_candidates_response -->

### 3.4 Mengubah Pilihan Centang Berkas (Selection)
- **Method & Path:** `PATCH /api/v1/scans/{{scan_id}}/selection`
- **Aksi yang Didukung:**
  - `select_all`: Centang semua berkas berstatus `baru`.
  - `select_none`: Hapus semua centangan.
  - `set`: Atur centang berkas tertentu berdasarkan daftar `candidate_ids`.
- **Respons (200 OK):**
<!-- AUTO:scan_selection_response -->
{blocks['scan_selection_response']}
<!-- /AUTO:scan_selection_response -->

---

## 4. ALUR 3: PEMILIHAN FORMAT PENAMAAN BERKAS DINAMIS

Mendukung personalisasi nama berkas sesuai urutan tombol di UI (`nama`, `tahun`, `jenis`, `bidang`, `nomor`).

### 4.1 Mendapatkan Komponen & Aturan Penamaan
- **Method & Path:** `GET /api/v1/naming/components`
- **Respons (200 OK):**
<!-- AUTO:naming_components_response -->
{blocks['naming_components_response']}
<!-- /AUTO:naming_components_response -->

### 4.2 Pratinjau Live Penamaan Berkas
- **Method & Path:** `POST /api/v1/naming/preview`
- **Respons Contoh Bawaan (Default Sample):**
<!-- AUTO:naming_preview_default_response -->
{blocks['naming_preview_default_response']}
<!-- /AUTO:naming_preview_default_response -->
- **Respons Contoh Kustom (Custom Sample):**
<!-- AUTO:naming_preview_custom_response -->
{blocks['naming_preview_custom_response']}
<!-- /AUTO:naming_preview_custom_response -->

---

## 5. ALUR 4: PENARIKAN BERKAS (KNOWLEDGE BASE & UNDUH ZIP)

### 5.1 Tarik ke Knowledge Base (Asinkron)
- **Method & Path:** `POST /api/v1/scans/{{scan_id}}/pull`
- **Respons (202 Accepted):**
<!-- AUTO:scan_pull_kb_response -->
{blocks['scan_pull_kb_response']}
<!-- /AUTO:scan_pull_kb_response -->

### 5.2 Tarik ke Folder Unduhan (Arsip ZIP)
- **Method & Path:** `POST /api/v1/scans/{{scan_id}}/pull`
- **Respons (202 Accepted):**
<!-- AUTO:scan_pull_zip_response -->
{blocks['scan_pull_zip_response']}
<!-- /AUTO:scan_pull_zip_response -->
- **Unduh ZIP:** `GET /api/v1/scans/{{scan_id}}/download` setelah status sesi `selesai`.

---

## 6. ALUR 5: UNGGAH BERKAS MANUAL & SINKRONISASI FOLDER LOKAL

### 6.1 Unggah Berkas PDF (Multipart Form Data)
- **Method & Path:** `POST /api/v1/ingest/upload-pdf`
- **Form Data:**
  - `files`: File PDF tunggal atau jamak.
  - `access_classification`: `publik` | `non_publik` (Wajib).
  - `document_role`: `corpus_eksisting` | `draft_kajian` (Wajib).
  - `naming_format`: String dipisah koma (contoh: `"nama,jenis,tahun,bidang"`).
  - `naming_separator`: `" "` | `"_"` | `"-"`.
  - `bidang`: Sektor regulasi (contoh: `"Perbankan"`).
- **Respons (200 OK):**
<!-- AUTO:upload_pdf_response -->
{blocks['upload_pdf_response']}
<!-- /AUTO:upload_pdf_response -->

### 6.2 Sinkronisasi Folder Lokal
- **Method & Path:** `POST /api/v1/scraping-sources/{{source_id}}/run`
- **Respons (202 Accepted):**
<!-- AUTO:source_run_response -->
{blocks['source_run_response']}
<!-- /AUTO:source_run_response -->

### 6.3 Daftar Berkas Sumber Folder
- **Method & Path:** `GET /api/v1/scraping-sources/{{source_id}}/files`
- **Respons (200 OK):**
<!-- AUTO:source_files_response -->
{blocks['source_files_response']}
<!-- /AUTO:source_files_response -->

---

## 7. ALUR 6: EKSPLORASI KNOWLEDGE BASE & PENCARIAN REGULASI

Pencarian regulasi pada MVP Fase 1 menggunakan **PostgreSQL Full-Text Search** berbasis `tsvector` dan `tsquery` berbobot (`title` [A], `regulation_number` [A], `articles.content_text` [B], `full_text` [C]) serta pencocokan nomor regulasi via indeks trigram GIN. Belum ada pencarian berbasis model vektor atau embedding pada Fase 1.

### 7.1 Daftar, Filter & Pencarian Dokumen KB
- **Method & Path:** `GET /api/v1/documents/`
- **Query Params:**
  - `q` (string, opsional): Kata kunci / frasa teks hukum (contoh: `modal inti bank umum`). Field `highlight` pada respons otomatis terisi cuplikan teks dengan tag `<mark>…</mark>` apabila parameter `q` diisi.
  - `mode` (string, opsional): Mode full-text PostgreSQL: `phrase` (default, frasa berurutan) | `all` (semua kata) | `web` (boolean websearch).
  - `regulation_number` (string, opsional): Pencocokan nomor regulasi via trigram (contoh: `POJK 10/POJK.03/2026`).
  - `regulation_type` (string, opsional): Filter jenis regulasi (contoh: `POJK`, `SEOJK`, `UU`, `PP`).
  - `category_id` (integer, opsional): Filter ID kategori folder KB.
  - `include_subcategories` (boolean, opsional): Sertakan subkategori jika `category_id` diisi (default `true`).
  - `status_keberlakuan` (string / array, opsional): Filter status keberlakuan: `berlaku`, `dicabut`, `diubah`, `tidak_diketahui`.
  - `document_role` (string, opsional): Filter peran dokumen: `corpus_eksisting`, `draft_kajian`.
  - `access_classification` (string, opsional): Filter klasifikasi akses: `publik`, `non_publik`.
  - `processing_status` (string, opsional): Filter status pemrosesan dokumen: `diterima`, `diproses`, `perlu_koreksi`, `terindeks`, `gagal`, `ditolak`.
  - `date_from` (string/date ISO `YYYY-MM-DD`, opsional): Filter tanggal rilis awal inklusif.
  - `date_to` (string/date ISO `YYYY-MM-DD`, opsional): Filter tanggal rilis akhir inklusif.
  - `year` (integer, opsional): Filter tahun rilis regulasi (contoh: `2026`).
  - `bidang` (string, opsional): Filter sektor regulasi (contoh: `Perbankan`, `Pasar Modal`, `BMKS`, `IKNB`).
  - `sort` (string, opsional): Pengurutan hasil pencarian: `relevance` (default bila `q` terisi), `release_date_desc` (default bila `q` kosong), `release_date_asc`, `created_desc` (waktu masuk KB terbaru), `created_asc` (waktu masuk KB terlama), `title_asc`.
  - `skip` (integer, opsional): Offset paginasi (default `0`, min `0`).
  - `limit` (integer, opsional): Batas dokumen per halaman (default `20`, min `1`, max `100`).

#### Contoh A: Daftar & Filter Dokumen (Tanpa Parameter `q`)
*Request:* `GET /api/v1/documents/?bidang=Perbankan&skip=0&limit=10`
- **Respons (200 OK):**
<!-- AUTO:documents_list_response -->
{blocks['documents_list_response']}
<!-- /AUTO:documents_list_response -->

#### Contoh B: Pencarian Full-Text & Highlight (Dengan Parameter `q`)
*Request:* `GET /api/v1/documents/?q=modal+inti&bidang=Perbankan`
- **Respons (200 OK):**
<!-- AUTO:documents_search_response -->
{blocks['documents_search_response']}
<!-- /AUTO:documents_search_response -->

---

## 8. ALUR 7: DETAIL DOKUMEN, PEMBACA TEKS & PENAMPIL PDF

### 8.1 Detail Lengkap Dokumen
- **Method & Path:** `GET /api/v1/documents/{{document_id}}`
- **Respons (200 OK):**
<!-- AUTO:document_detail_response -->
{blocks['document_detail_response']}
<!-- /AUTO:document_detail_response -->

### 8.2 Membaca Teks Mentah Dokumen
- **Method & Path:** `GET /api/v1/documents/{{document_id}}/text`
- **Query Params:** `offset` (karakter awal, default `0`), `limit` (panjang karakter, default `20000`, maks `100000`).
- **Respons (200 OK):**
<!-- AUTO:document_text_response -->
{blocks['document_text_response']}
<!-- /AUTO:document_text_response -->

### 8.3 Menampilkan Berkas PDF Asli di Browser
- **Method & Path:** `GET /api/v1/documents/{{document_id}}/pdf`
- **Query Parameter:** `download` (boolean, opsional, default `false`). Jika `true`, header `Content-Disposition` bernilai `attachment` (memicu download berkas langsung). Jika `false`, bernilai `inline` (untuk pratinjau browser).
- **Header Respons:**
  - `Content-Type: application/pdf`
  - `Content-Disposition: inline; filename="Nama Standar.pdf"; filename*=UTF-8''Nama%20Standar.pdf` (atau `attachment; ...` bila `download=true`)
  - `Access-Control-Expose-Headers: Content-Disposition, Content-Length` (dapat diakses frontend via CORS)
- **Integrasi Frontend & Pratinjau:**
  - Dapat langsung dimuat dalam tag `<iframe>`, `<embed>`, `<object>`, atau library PDF viewer seperti `pdf.js` / `@react-pdf-viewer`.
  - Contoh tag HTML:
    ```html
    <iframe src="http://localhost:8000/api/v1/documents/1/pdf" width="100%" height="800px" />
    ```
  - **Membaca Nama Berkas Asli:** Gunakan parsing parameter `filename*` dari header `Content-Disposition` (lihat contoh kode di §1.4).
  - **Perilaku 403 Forbidden:** Jika dokumen berstatus `non_publik` dan autentikasi belum aktif, endpoint mengembalikan galat 403 dengan pesan `"Dokumen non-publik hanya dapat dibuka setelah login diaktifkan."`.

---

## 9. ALUR 8: KURASI & KOREKSI METADATA SERTA ANTREAN PENANGANAN GAGAL

### 9.1 Koreksi Metadata Dokumen
- **Method & Path:** `PATCH /api/v1/documents/{{document_id}}/metadata`
- **Body:** Mendukung pembaruan `title`, `regulation_number`, `regulation_type`, `release_date`, `bidang`, `category_id`, `status_keberlakuan`, `access_classification`, `document_role`.
- **Respons (200 OK):**
<!-- AUTO:document_patch_metadata_response -->
{blocks['document_patch_metadata_response']}
<!-- /AUTO:document_patch_metadata_response -->

### 9.2 Daftar Antrean Gagal (Ingest Failures)
- **Method & Path:** `GET /api/v1/ingest/failures`
- **Query Params:** `job_id`, `failure_type`, `follow_up_status` (`belum_ditangani`, `diproses_ulang`, `diabaikan`, `all`), `include_duplicates` (`false`), `skip` (`0`), `limit` (`50`).
- **Respons (200 OK):**
<!-- AUTO:failures_list_response -->
{blocks['failures_list_response']}
<!-- /AUTO:failures_list_response -->

### 9.3 Mencoba Ulang (Retry) Berkas Gagal
- **Method & Path:** `POST /api/v1/ingest/failures/{{failure_id}}/retry`
- **Respons (200 OK):**
<!-- AUTO:failure_retry_response -->
{blocks['failure_retry_response']}
<!-- /AUTO:failure_retry_response -->

### 9.4 Mengabaikan (Ignore) Berkas Gagal
- **Method & Path:** `PATCH /api/v1/ingest/failures/{{failure_id}}`
- **Body:** `{{"follow_up_status": "diabaikan", "handling_note": "Catatan alasan pengabaian"}}`
- **Respons (200 OK):**
<!-- AUTO:failure_ignore_response -->
{blocks['failure_ignore_response']}
<!-- /AUTO:failure_ignore_response -->

### 9.5 Deteksi Duplikat Identitas Regulasi (Langkah 17)
- **Aturan Duplikasi:** Bila regulasi berjenis dan bernomor sama (`identity_key` kanonik `JENIS|NOMOR|TAHUN`), sistem mempertahankan dokumen dengan `page_count` terbanyak (atau ukuran berkas terbesar jika halaman tidak diketahui, atau ID terlama jika masih seri). Dokumen yang kalah dinonaktifkan (`is_active=false`) dengan `duplicate_of_id` mengarah ke dokumen pemenang.
- **Pengecualian:** Dokumen yang pernah menjadi duplikat lalu diaktifkan kembali secara manual oleh admin (`PUT /documents/{{id}}/active`) tidak akan dinonaktifkan ulang secara otomatis.
- **Integrasi Ekstraksi (Data/ML):** `PATCH /api/v1/internal/documents/{{id}}/extraction`
  - Mendukung field opsional `kunci_identitas` (alias `identity_key`, string maks 120) dan `jumlah_halaman` (alias `page_count`, integer >= 1).
  - Respons sukses 200 menyertakan objek `duplikat`:
    ```json
    {{
      "identity_key": "POJK|11|2022",
      "kept_document_id": 1,
      "deactivated_document_ids": [2],
      "rule": "page_count"
    }}
    ```
    atau `null` jika tidak ada dokumen yang dinonaktifkan.
- **Endpoint Backfill Massal:** `PATCH /api/v1/internal/documents/identity`
  - Body: daftar maksimal 500 item `[{{"document_id": 1, "kunci_identitas": "POJK|11|2022", "jumlah_halaman": 25}}]`.
  - Respons: `{{"updated": 1, "not_found": [], "duplicates": [...]}}`.
- **Penyaringan & Dashboard Frontend:**
  - `GET /api/v1/documents/?duplikat=true&include_inactive=true`: menampilkan dokumen nonaktif hasil deteksi duplikat identitas.
  - `GET /api/v1/dashboard/summary`: menyertakan metrik `kb.duplicate_documents`.

---

## 10. ALUR 9: DASHBOARD RINGKASAN EKSEKUTIF

### 10.1 Ringkasan Metrik Dashboard
- **Method & Path:** `GET /api/v1/dashboard/summary`
- **Respons (200 OK):**
<!-- AUTO:dashboard_summary_response -->
{blocks['dashboard_summary_response']}
<!-- /AUTO:dashboard_summary_response -->

---

## 11. GERBANG ANALISA (`/api/v1/ml/*`)

Layanan analisa regulasi dan harmonisasi milik lapisan data (`hero bridge serve`) disediakan terpadu melalui gerbang backend di `/api/v1/ml/*`. Backend bertindak sebagai gerbang tunggal untuk memvalidasi hak akses (proteksi dokumen nonaktif dan dokumen non-publik), menyaring hasil pencarian/korpus sebelum dikembalikan ke antarmuka pengguna, serta mencatat jejak audit harmonisasi regulasi.

Frontend cukup memanggil satu asal (`API_BASE_URL` backend) tanpa perlu menghubungkan langsung ke port lapisan data.

### 11.1 Kesiapan Layanan Analisa
- **Method & Path:** `GET /api/v1/ml/health`
- **Tujuan:** Memeriksa kesiapan layanan analisa, ketersediaan indeks vektor, dan korpus dokumen regulasi.

### 11.2 Daftar Dokumen Siap Analisa
- **Method & Path:** `GET /api/v1/ml/dokumen`
- **Parameter Query:**
  - `peran` (opsional): `corpus_eksisting` | `draft_kajian`
  - `limit` (opsional): integer `1-500` (default: `50`)
- **Penyaringan Backend:** Dokumen nonaktif dan non-publik (saat mode proteksi aktif) otomatis disaring. Respons memuat `disaring_backend` yang mencatat jumlah dokumen yang disaring.

### 11.3 Analisa Struktur & Poin Kunci Dokumen (Sinkron)
- **Method & Path:** `GET /api/v1/ml/analisa/{{document_id}}`
- **Parameter Path:** `document_id` (integer ID dokumen backend)
- **Parameter Query:**
  - `mode` (opsional): `deterministik` (default) | `ai`
  - `segar` (opsional): boolean (default: `false`)
- **Proteksi Akses:** Mengembalikan `404` jika dokumen tidak ditemukan atau telah dinonaktifkan (`dokumen_nonaktif`), dan `403` jika dokumen non-publik diakses saat login belum aktif.

### 11.4 Memulai Analisa di Latar Belakang (Asynchronous Job)
- **Method & Path:** `POST /api/v1/ml/analisa/{{document_id}}/mulai`
- **Tujuan:** Menjalankan analisa AI sebagai job latar belakang agar tidak terputus oleh batas waktu proxy Cloudflare (~100 detik).
- **Parameter Query:**
  - `mode` (opsional): `ai` (default) | `deterministik`
  - `segar` (opsional): boolean (default: `false`)
- **Proteksi Akses:** Memvalidasi hak akses dokumen (404/403) dan ketersediaan layanan ML (503) **sebelum** job dibuat. Bila validasi gagal, tidak ada job yang dibuat.
- **Respons (200 OK):**
```json
{{
  "job_id": "a1b2c3d4e5f67890abcdef1234567890",
  "status": "berjalan"
}}
```

### 11.5 Polling Status Job Analisa
- **Method & Path:** `GET /api/v1/ml/analisa-job/{{job_id}}`
- **Parameter Path:** `job_id` (string hex identifikasi job)
- **Anjuran Polling:** Frontend disarankan melakukan polling setiap **3 detik**.
- **Kepemilikan Job:** Saat autentikasi aktif (`AUTH_ENABLED=true`), hanya pengguna pembuat job yang berhak membaca status/hasil job. Permintaan dari pengguna lain akan menghasilkan galat `404 job_tidak_ditemukan`.
- **Status Respons:**
  - **Status `berjalan`:**
```json
{{
  "job_id": "a1b2c3d4e5f67890abcdef1234567890",
  "status": "berjalan",
  "document_id": 42,
  "mode": "ai",
  "berjalan_detik": 6.2
}}
```
  - **Status `selesai`:**
```json
{{
  "job_id": "a1b2c3d4e5f67890abcdef1234567890",
  "status": "selesai",
  "document_id": 42,
  "mode": "ai",
  "berjalan_detik": 18.5,
  "hasil": {{
    "skor_validitas": 85.0,
    "struktur": {{ ... }},
    "cache": {{ "hit": false, "basi": false }}
  }}
}}
```
  - **Status `gagal`:**
```json
{{
  "job_id": "a1b2c3d4e5f67890abcdef1234567890",
  "status": "gagal",
  "document_id": 42,
  "mode": "ai",
  "berjalan_detik": 960.0,
  "error": {{
    "status_code": 504,
    "detail": {{
      "code": "analisa_terlalu_lama",
      "message": "Analisa melebihi batas waktu maksimal."
    }}
  }}
}}
```
- **Kode Galat Spesifik:**
  - `404 Not Found` (`code: job_tidak_ditemukan`): Job tidak ada, telah dibersihkan setelah TTL 1 jam, atau bukan milik pengguna saat ini.
  - `504 Gateway Timeout` (`code: analisa_terlalu_lama`): Eksekusi job melampaui batas waktu maksimal (`ML_JOB_TIMEOUT_SECONDS + 60` detik).

> [!NOTE]
> **Batas Waktu Layanan ML & Hubungannya dengan Fallback Cache Basi:**
> - `ML_TIMEOUT_SECONDS`: batas waktu tunggu untuk panggilan sinkron (default: 300.0 detik / 5 menit).
> - `ML_JOB_TIMEOUT_SECONDS`: batas waktu tunggu untuk panggilan di dalam job (default: 900.0 detik / 15 menit).
> - Nilai `<= 0` berarti tanpa batas tunggu. Namun, menonaktifkan batas tunggu akan **mematikan fallback otomatis ke cache basi (skenario #55)** saat layanan AI mengalami gangguan/stuck, karena timeout HTTP (504) tidak pernah terpicu.

### 11.6 Pencarian Klausul Relevan Regulasi
- **Method & Path:** `GET /api/v1/ml/analisa/{{document_id}}/klausul`
- **Parameter Query:**
  - `kebutuhan` (wajib): string minimal 3 karakter
  - `k` (opsional): integer `1-20` (default: `5`)

### 11.7 Harmonisasi Draft Regulasi
- **Method & Path:** `POST /api/v1/ml/harmonisasi/{{document_id}}`
- **Body:** `null` (membandingkan terhadap seluruh korpus yang diizinkan) atau daftar array ID dokumen pembanding `[id1, id2, ...]`.
- **Penyaringan & Audit:** Backend membatasi korpus pembanding pada dokumen aktif dan diizinkan, membuang temuan/kandidat dokumen nonaktif, mengosongkan ID rujukan di luar korpus, serta mencatat jejak audit `RUN_HARMONIZATION`.

### 11.8 Pencarian Semantik Regulasi
- **Method & Path:** `GET /api/v1/ml/cari`
- **Parameter Query:**
  - `q` (wajib): kata kunci minimal 2 karakter
  - `metode` (opsional): `lexical` | `lsa` (default jika kosong) | `semantic` | `hybrid` | `pgvector`
  - `k` (opsional): `1-50` (default: `10`)

### 11.9 Pencarian Pasal Serupa
- **Method & Path:** `GET /api/v1/ml/pasal-mirip`
- **Parameter Query:**
  - `teks` (wajib): kutipan teks pasal minimal 20 karakter
  - `k` (opsional): `1-50` (default: `10`)
  - `kecuali_dokumen` (opsional): ID dokumen draft untuk dikecualikan dari pembanding
  - `hanya_publik` (opsional): boolean (dipaksa `true` saat mode proteksi non-publik aktif)

### 11.10 Tanggapan Temuan Harmonisasi (US-49 #71)
- **PUT /api/v1/documents/{{document_id}}/harmonisasi/tanggapan**
  - **Izin:** `TANGGAPAN_TINJAU` (Analis, Pilot User)
  - **Body:**
    ```json
    {{
      "temuan": {{ "...objek temuan harmonisasi..." }},
      "penilaian": "valid | tidak_relevan",
      "catatan": "Catatan analis maksimal 2000 karakter",
      "run_id": 123
    }}
    ```
  - **Perilaku:** Server menghitung `kunci_temuan` berbasis hash SHA-256 murni dari substansi temuan (disimpan pada kolom DB varchar(64)) sehingga stabil terhadap perubahan ID ML. Dua temuan dengan jenis, pasal_draft, pembanding, dan pasal_pembanding yang sama akan berbagi satu tanggapan (disengaja, agar penandaan bertahan saat harmonisasi diulang). Melakukan upsert penilaian dan mencatat audit `TANGGAPAN_TEMUAN`. Hanya berlaku untuk dokumen `draft_kajian` (422 jika `corpus_eksisting`). Payload temuan dibatasi maks 20.000 karakter dan wajib memuat field jenis.
- **GET /api/v1/documents/{{document_id}}/harmonisasi/tanggapan**
  - **Izin:** `KB_BACA`
  - **Perilaku:** Mengembalikan daftar seluruh tanggapan analis yang tersimpan untuk dokumen draft tersebut.
- **DELETE /api/v1/documents/{{document_id}}/harmonisasi/tanggapan/{{kunci_temuan}}**
  - **Izin:** `TANGGAPAN_TINJAU`
  - **Perilaku:** Menghapus penilaian analis dan mengembalikan temuan ke status belum dinilai.
- **GET /api/v1/harmonisasi/tanggapan/rekap**
  - **Izin:** `KB_BACA`
  - **Parameter Query:** `dari`, `sampai`, `document_id`, `format` (`json` atau `csv`).
  - **Perilaku:** Mengembalikan rekapitulasi jumlah valid vs tidak relevan per jenis temuan (dan total) untuk evaluasi recall (#74), menghormati hak akses dokumen (403/404 bila document_id tanpa hak akses). Format CSV menyertakan UTF-8 BOM.

### 11.11 Ekspor Laporan Harmonisasi (US-50 #73)
- **Method & Path:** `GET /api/v1/documents/{{document_id}}/harmonisasi/ekspor`
- **Izin:** `ANALISA_EKSPOR` (Analis)
- **Parameter Query:**
  - `format` (opsional): `docx` (default) | `csv` | `json` | `xlsx`
  - `run_id` (opsional): ID riwayat eksekusi harmonisasi tertentu
- **Perilaku:** Mengambil hasil harmonisasi tersimpan (cache atau run) tanpa memanggil ML, menyaring rujukan nonaktif/non-publik, menggabungkan tanggapan analis, dan menghasilkan dokumen laporan sesuai format.
- **Kode Galat:** 404 `harmonisasi_belum_ada` bila belum pernah diharmonisasi, 422 `bukan_draft` bila bukan `draft_kajian`.
- **Audit:** Mencatat jejak audit `EXPORT_HARMONIZATION`.

### 11.12 Ekspor Catatan Dinas Harmonisasi (US-52 #76 / Weekly #10)
- **Method & Path:** `POST /api/v1/documents/{{document_id}}/harmonisasi/ekspor/catatan-dinas`
- **Izin:** `ANALISA_EKSPOR` (Analis)
- **Content-Type:** `application/json`
- **Body JSON (CatatanDinasExportIn):**
  - `format` (opsional): `"docx"` (default) | `"pdf"`
  - `run_id` (opsional): ID riwayat eksekusi harmonisasi tertentu
  - `pakai_ai` (opsional, boolean): Gunakan narasi AI untuk Butir 1 (default `false`)
  - `nomor_cd` (opsional, string, maks 60): Nomor Catatan Dinas (bawaan: `settings.cd_placeholder_nomor_cd` = `"CD-xx/…/xxxx"`)
  - `yth` (opsional, string, maks 200): Kepada / Yth. (bawaan baku: `settings.cd_default_yth` = `"Kepala Departemen"`)
  - `dari` (opsional, string, maks 200): Dari (bawaan baku: `settings.cd_default_dari` = `"Analis Eksekutif"`)
  - `sifat` (opsional, string, maks 60): Sifat surat (bawaan: `settings.cd_default_sifat` = `"Biasa"`)
  - `lampiran` (opsional, string, maks 120): Lampiran (bawaan: `settings.cd_default_lampiran` = `"-"`)
  - `hal` (opsional, string, maks 300): Perihal (bawaan: `"Tanggapan atas <judul draf>"`, tidak menduplikasi jika judul sudah diawali kata tersebut)
  - `tanggal` (opsional, date YYYY-MM-DD): Tanggal Catatan Dinas (bawaan: `settings.cd_placeholder_tanggal` = `"…"` karena diisi manual pengguna; bila diisi, diformat misal `13 November 2026`)
  - `unit_peminta` (opsional, string, maks 200): Unit kerja peminta nota dinas (bawaan: `"…"`)
  - `nomor_nd` (opsional, string, maks 60): Nomor Nota Dinas permintaan (bawaan: `"ND-xx/…/xxxx"`)
  - `tanggal_nd` (opsional, date YYYY-MM-DD): Tanggal Nota Dinas permintaan (bawaan: `"…"`)
  - `hal_nd` (opsional, string, maks 300): Perihal Nota Dinas permintaan (bawaan: `"…"`)
  - `catatan_tambahan` (opsional, string, maks 4000): Catatan tambahan pada Butir 4 (bila kosong, butir 4 dilewati)
  - `penandatangan_jabatan` (opsional, string, maks 200): Jabatan penandatangan (bawaan: `"…"`)
  - `penandatangan_nama` (opsional, string, maks 200): Nama penandatangan (bawaan: `"…"`)
  - `penandatangan_nip` (opsional, string, maks 30): NIP penandatangan (bawaan: `"…"`)
- **Headers Respons:**
  - `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (DOCX) atau `application/pdf` (PDF)
  - `Content-Disposition`: `attachment; filename="catatan_dinas_<slug>_<id>.<ext>"; filename*="UTF-8''..."`
  - `X-Catatan-Dinas-AI`: `"dipakai"` | `"tidak_tersedia"` (bila `pakai_ai=true`)
- **Kode Galat:** 404 `harmonisasi_belum_ada` bila belum pernah diharmonisasi, 422 `bukan_draft` bila bukan `draft_kajian`, 422 bila batas panjang parameter terlampaui.
- **Audit:** Mencatat jejak audit `EXPORT_HARMONIZATION`.

---

## 12. TABEL REFERENSI ENUM & LABEL BAHASA INDONESIA

<!-- AUTO:enum_tables -->
{blocks['enum_tables']}
<!-- /AUTO:enum_tables -->

---

## 13. DAFTAR KODE GALAT HTTP & PENANGANAN DI UI

| Kode HTTP | Makna Teknis | Penyebab Umum | Aksi UI yang Disarankan |
|---|---|---|---|
| **400 Bad Request** | Permintaan tidak valid | URL sumber tidak valid, folder di luar akar yang diizinkan | Tampilkan banner galat dengan pesan dari respons. |
| **403 Forbidden** | Akses ditolak | Mengakses PDF non-publik saat mode proteksi aktif | Tampilkan dialog izin akses atau peringatan login. |
| **404 Not Found** | Data tidak ditemukan | ID dokumen, scan, atau sumber tidak ditemukan | Arahkan pengguna kembali ke halaman daftar. |
| **409 Conflict** | Konflik status | Sesi sedang berjalan atau mencoba retry job aktif | Berikan notifikasi bahwa proses sedang berjalan di latar belakang. |
| **413 Payload Too Large** | Berkas melebihi batas | Ukuran unggah PDF melebihi batas (default {max_upload_mb} MB) | Peringatkan pengguna untuk mengunggah berkas lebih kecil. |
| **422 Unprocessable** | Validasi skema gagal | Komponen format nama salah, field wajib kosong | Sorot field formulir yang bersangkutan dengan pesan spesifik. |
| **503 Service Unavailable** | Layanan database/AI sibuk | Koneksi database terputus atau komponen ML offline | Tampilkan pesan coba lagi beberapa saat. |

---

## 14. CATATAN & PERTANYAAN UNTUK FRONTEND

1. **Komponen Penamaan Berulang:** Backend mengizinkan tombol komponen penamaan yang sama diklik lebih dari sekali (misal: `["tahun", "nama", "tahun"]`). Apakah UI telah mendukung representasi chip/badge yang dapat diurutkan secara drag-and-drop?
2. **Karakter Pemisah Penamaan:** Pemisah default adalah spasi `" "`. Pilihan lain adalah `"_"` dan `"-"`. Jika pengguna tidak memilih pemisah, backend otomatis menggunakan spasi.
3. **Pemberitahuan Status Asinkron:** Disarankan agar frontend menggunakan library seperti React Query / SWR dengan konfigurasi `refetchInterval: 2000` saat sesi berada dalam status `memindai` atau `menarik`.
"""
    contract_path.parent.mkdir(parents=True, exist_ok=True)
    contract_path.write_text(doc_content, encoding="utf-8")
    print(f"Kontrak API berhasil ditulis ke: {contract_path}")


def build_openapi_snapshot(output_dir: Path | None = None):
    target_dir = Path(output_dir) if output_dir else (BASE_DIR / "docs" / "api")
    openapi_path = target_dir / "openapi-fase1.json"
    openapi_path.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    openapi_path.write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Snapshot OpenAPI berhasil ditulis ke: {openapi_path}")


def build_http_requests(output_dir: Path | None = None):
    target_dir = Path(output_dir) if output_dir else (BASE_DIR / "docs" / "api")
    http_path = target_dir / "hero-fase1.http"
    http_path.parent.mkdir(parents=True, exist_ok=True)
    http_content = """### HERO Backend Fase 1 - REST Client Collection
### Jalankan request di bawah secara berurutan menggunakan ekstensi REST Client VS Code.

@baseUrl = http://127.0.0.1:8000/api/v1

### 1. Health Check
GET {{baseUrl}}/health
Accept: application/json

### 2. Naming: Get Available Components
GET {{baseUrl}}/naming/components
Accept: application/json

### 3. Naming: Live Preview
POST {{baseUrl}}/naming/preview
Content-Type: application/json

{
  "naming_format": ["nomor", "nama", "tahun", "bidang"],
  "naming_separator": "_",
  "sample": {
    "title": "Kesehatan Bank Perkreditan Rakyat",
    "regulation_number": "POJK 12/POJK.03/2025",
    "release_date": "2025-06-15",
    "bidang": "Perbankan"
  }
}

### 4. Scraping Source: Create Web Source
POST {{baseUrl}}/scraping-sources/
Content-Type: application/json

{
  "name": "JDIH ESDM",
  "url": "https://jdih.esdm.go.id",
  "source_type": "situs_web",
  "crawl_depth": 2,
  "default_access_classification": "publik",
  "default_document_role": "corpus_eksisting",
  "default_naming_format": ["nomor", "nama", "tahun"],
  "default_naming_separator": " ",
  "is_active": true
}

### 5. Scraping Source: List All Sources
GET {{baseUrl}}/scraping-sources/
Accept: application/json

### 6. Scan: Start Website Scan
POST {{baseUrl}}/scans/
Content-Type: application/json

{
  "source_id": 1,
  "crawl_depth": 1,
  "max_pages": 10
}

### 7. Scan: Get Detail Sesi Scan (Ganti ID sesuai hasil di atas)
GET {{baseUrl}}/scans/1
Accept: application/json

### 8. Scan: List Candidates
GET {{baseUrl}}/scans/1/candidates?match_status=baru
Accept: application/json

### 9. Scan: Pull Candidates to Knowledge Base
POST {{baseUrl}}/scans/1/pull
Content-Type: application/json

{
  "destination": "knowledge_base",
  "naming_format": ["nama", "tahun", "bidang"],
  "naming_separator": "_"
}

### 10. Documents: List & Filter KB
GET {{baseUrl}}/documents/?bidang=Perbankan&skip=0&limit=10
Accept: application/json

### 11. Documents: Search Full-Text & Highlight
GET {{baseUrl}}/documents/?q=modal+inti&bidang=Perbankan
Accept: application/json

### 12. Documents: Get Detail (Ganti ID)
GET {{baseUrl}}/documents/1
Accept: application/json

### 13. Documents: Read Text (Ganti ID)
GET {{baseUrl}}/documents/1/text?offset=0&limit=20000
Accept: application/json

### 14. Documents: Open PDF Inline (Ganti ID)
GET {{baseUrl}}/documents/1/pdf
Accept: application/pdf

### 15. Documents: Patch Metadata Koreksi
PATCH {{baseUrl}}/documents/1/metadata
Content-Type: application/json

{
  "title": "Penyelenggaraan Usaha Bank Umum Terkoreksi",
  "regulation_number": "POJK 10/POJK.03/2026",
  "bidang": "Perbankan",
  "status_keberlakuan": "berlaku"
}

### 16. Ingest: List Failures Queue
GET {{baseUrl}}/ingest/failures
Accept: application/json

### 17. Ingest: Retry Failure (Ganti ID)
POST {{baseUrl}}/ingest/failures/1/retry
Accept: application/json

### 18. Ingest: Ignore Failure (Ganti ID)
PATCH {{baseUrl}}/ingest/failures/1
Content-Type: application/json

{
  "follow_up_status": "diabaikan",
  "handling_note": "Abaikan berkas corrupt hasil pengujian."
}

### 19. Dashboard: Summary
GET {{baseUrl}}/dashboard/summary
Accept: application/json
"""
    http_path.write_text(http_content, encoding="utf-8")
    print(f"REST Client collection berhasil ditulis ke: {http_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pembangkit Kontrak API HERO Backend Fase 1")
    parser.add_argument("--output-dir", type=str, default=None, help="Direktori target output (default: docs/api)")
    args = parser.parse_args()
    out = Path(args.output_dir) if args.output_dir else None
    run_contract_builder(output_dir=out)
