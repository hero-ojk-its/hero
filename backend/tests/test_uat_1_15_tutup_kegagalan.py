"""
tests/test_uat_1_15_tutup_kegagalan.py
UAT Fase 1 No 1.15: setelah "Proses Ulang" kegagalan ekstraksi, ekstraksi ulang berhasil (dokumen terindeks) tetapi
catatan kegagalan tetap 'diproses_ulang' selamanya.

Keputusan QA (opsi a): saat hasil ekstraksi membuat dokumen AKTIF dan TERINDEKS, catatan kegagalan terbuka milik
dokumen itu (status selain 'diabaikan') ditutup ke 'diabaikan', resolved_document_id = dokumen, handling_note
keterangan, reason_code TIDAK diubah, audit UPDATE_FAILURE dengan before/after + alasan_tutup.
Data rekaan; tanpa jaringan.
"""
import pytest

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.category import Category
from app.models.document import Document
from app.models.enums import (
    JenisKegagalan,
    KlasifikasiAkses,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
    StatusTindakLanjut,
)
from app.models.ingest_failure import IngestFailure
from app.services.failure_service import (
    ALASAN_TUTUP_EKSTRAKSI_BERHASIL,
    CATATAN_TUTUP_EKSTRAKSI_BERHASIL,
)
from tests.conftest import make_pdf

H = {"X-Internal-API-Key": settings.internal_api_key}

HASIL_BAIK = {
    "title": "Surat Edaran OJK Rekaan tentang Uji Tutup Kegagalan",
    "regulation_number": "7/SEOJK.04/2019",
    "regulation_type": "SEOJK",
    "release_date": "2019-05-10",
    "extraction_method": "teks_langsung",
    "full_text": "Isi lengkap surat edaran rekaan untuk pengujian.",
    "confidence": {"title": 0.95, "regulation_number": 0.95, "regulation_type": 0.95, "release_date": 0.95},
}
GALAT = {"error": {"code": "ekstraksi_gagal", "message": "Percobaan ekstraksi habis (rekaan)."}}


@pytest.fixture
def dokumen(db_session, test_storage):
    """Dua dokumen rekaan berstatus 'diproses' (siap menerima hasil ekstraksi)."""
    cat = db_session.query(Category).filter(Category.name == "POJK").first()
    ids = []
    for i in (1, 2):
        pdf = make_pdf(f"Dokumen UAT 1.15 {i}")
        rel = test_storage.save_pdf(pdf, filename_hint=f"uat115_{i}.pdf", subdir="pdf/_inbox")
        d = Document(
            title=f"Dokumen UAT 1.15 {i}",
            regulation_number=f"{i}/SEOJK.04/2019",
            file_path_pdf=rel,
            file_hash=f"hash_uat115_{i}",
            file_size_bytes=len(pdf),
            access_classification=KlasifikasiAkses.publik,
            document_role=PeranDokumen.corpus_eksisting,
            status_keberlakuan=StatusKeberlakuan.berlaku,
            processing_status=StatusPemrosesan.diproses,
            extraction_attempts=1,
            category_id=cat.id if cat else None,
        )
        db_session.add(d)
        db_session.flush()
        ids.append(d.id)
    db_session.commit()
    return ids


def _gagal_lalu_retry(client, db_session, doc_id: int) -> int:
    """Ekstraksi gagal -> catatan kegagalan -> Proses Ulang (requeued, diproses_ulang). Kembalikan id kegagalan."""
    r = client.patch(f"/api/v1/internal/documents/{doc_id}/extraction?force=true", json=GALAT, headers=H)
    assert r.status_code == 200, r.text
    fid = r.json()["failure_id"]
    rr = client.post(f"/api/v1/ingest/failures/{fid}/retry")
    assert rr.status_code == 200, rr.text
    assert rr.json()["outcome"] == "requeued"
    f = db_session.get(IngestFailure, fid)
    db_session.refresh(f)
    assert f.follow_up_status == StatusTindakLanjut.diproses_ulang
    return fid


def _kirim_hasil(client, doc_id: int, payload=None):
    r = client.patch(f"/api/v1/internal/documents/{doc_id}/extraction?force=true", json=payload or HASIL_BAIK, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def _audit_tutup(db_session, fid: int):
    return [
        a for a in db_session.query(AuditLog).filter(
            AuditLog.action == "UPDATE_FAILURE", AuditLog.target_resource == f"ingest_failure:{fid}"
        ).all()
        if (a.detail or {}).get("alasan_tutup") == ALASAN_TUTUP_EKSTRAKSI_BERHASIL
    ]


def _kegagalan_lain(db_session, doc_id: int, status: StatusTindakLanjut, **kw) -> int:
    f = IngestFailure(
        job_id=db_session.get(Document, doc_id).job_id or _job_sistem(db_session),
        original_filename=kw.pop("original_filename", "rekaan.pdf"),
        failure_type=kw.pop("failure_type", JenisKegagalan.kesalahan_internal),
        reason_code=kw.pop("reason_code", "penempatan_gagal"),
        message="rekaan",
        is_retryable=True,
        file_hash="hash_rekaan_lain",
        file_size_bytes=1,
        document_id=doc_id,
        ingest_options={},
        follow_up_status=status,
        **kw,
    )
    db_session.add(f)
    db_session.commit()
    return f.id


def _job_sistem(db_session) -> int:
    from app.models.job_ingest import JobIngest
    from app.models.enums import JenisJobIngest, StatusJobIngest
    j = JobIngest(job_type=JenisJobIngest.unggah_manual, triggered_by="system", source_ref="system:uji115",
                  status=StatusJobIngest.selesai)
    db_session.add(j)
    db_session.flush()
    return j.id


# ---------------------------------------------------------------------------

def test_t01_retry_lalu_terindeks_menutup_kegagalan_dan_audit(client, db_session, dokumen):
    doc_id = dokumen[0]
    fid = _gagal_lalu_retry(client, db_session, doc_id)

    data = _kirim_hasil(client, doc_id)
    assert data["status"] == "terindeks"

    f = db_session.get(IngestFailure, fid)
    db_session.refresh(f)
    assert f.follow_up_status == StatusTindakLanjut.diabaikan
    assert f.resolved_document_id == doc_id
    assert f.handling_note == CATATAN_TUTUP_EKSTRAKSI_BERHASIL
    assert f.reason_code == "ekstraksi_gagal"  # alasan gagal asli tidak diubah
    assert f.failure_type == JenisKegagalan.ekstraksi_gagal

    audit = _audit_tutup(db_session, fid)
    assert len(audit) == 1
    det = audit[0].detail
    assert audit[0].user_id is None
    assert det["before"]["status"] == "diproses_ulang"
    assert det["before"]["resolved_document_id"] is None
    assert det["after"] == {
        "status": "diabaikan",
        "catatan": CATATAN_TUTUP_EKSTRAKSI_BERHASIL,
        "resolved_document_id": doc_id,
    }
    assert det["document_id"] == doc_id and det["pelaku"] == "sistem"

    hasil = db_session.query(AuditLog).filter(
        AuditLog.action == "EXTRACTION_RESULT", AuditLog.target_resource == f"document:{doc_id}"
    ).order_by(AuditLog.id.desc()).first()
    assert hasil.detail.get("kegagalan_ditutup") == [fid]


def test_t02_belum_ditangani_milik_dokumen_ikut_ditutup_yang_diabaikan_tidak(client, db_session, dokumen):
    doc_id = dokumen[0]
    terbuka = _kegagalan_lain(db_session, doc_id, StatusTindakLanjut.belum_ditangani)
    sudah = _kegagalan_lain(db_session, doc_id, StatusTindakLanjut.diabaikan, handling_note="diabaikan manual")

    _kirim_hasil(client, doc_id)

    f_terbuka = db_session.get(IngestFailure, terbuka)
    f_sudah = db_session.get(IngestFailure, sudah)
    db_session.refresh(f_terbuka)
    db_session.refresh(f_sudah)
    assert f_terbuka.follow_up_status == StatusTindakLanjut.diabaikan
    assert f_terbuka.reason_code == "penempatan_gagal"
    assert len(_audit_tutup(db_session, terbuka)) == 1
    # yang sudah tertutup tidak disentuh
    assert f_sudah.handling_note == "diabaikan manual"
    assert f_sudah.resolved_document_id is None
    assert _audit_tutup(db_session, sudah) == []


def test_t03_kegagalan_dokumen_lain_tidak_berubah(client, db_session, dokumen):
    doc_a, doc_b = dokumen
    fid_a = _gagal_lalu_retry(client, db_session, doc_a)
    fid_b = _gagal_lalu_retry(client, db_session, doc_b)

    _kirim_hasil(client, doc_a)

    fa = db_session.get(IngestFailure, fid_a)
    fb = db_session.get(IngestFailure, fid_b)
    db_session.refresh(fa)
    db_session.refresh(fb)
    assert fa.follow_up_status == StatusTindakLanjut.diabaikan
    assert fb.follow_up_status == StatusTindakLanjut.diproses_ulang
    assert fb.resolved_document_id is None and fb.handling_note is None
    assert _audit_tutup(db_session, fid_b) == []


def test_t04_dokumen_nonaktif_tidak_ditutup(client, db_session, dokumen):
    doc_id = dokumen[0]
    fid = _gagal_lalu_retry(client, db_session, doc_id)
    d = db_session.get(Document, doc_id)
    d.is_active = False
    db_session.commit()

    _kirim_hasil(client, doc_id)

    f = db_session.get(IngestFailure, fid)
    db_session.refresh(f)
    assert f.follow_up_status == StatusTindakLanjut.diproses_ulang
    assert f.resolved_document_id is None and f.handling_note is None
    assert _audit_tutup(db_session, fid) == []


def test_t05_ekstraksi_gagal_lagi_tidak_ditutup(client, db_session, dokumen):
    doc_id = dokumen[0]
    fid = _gagal_lalu_retry(client, db_session, doc_id)

    r = client.patch(f"/api/v1/internal/documents/{doc_id}/extraction?force=true", json=GALAT, headers=H)
    assert r.status_code == 200
    assert r.json()["status"] == "gagal_dicatat"

    f = db_session.get(IngestFailure, fid)
    db_session.refresh(f)
    assert f.follow_up_status == StatusTindakLanjut.diproses_ulang
    assert f.handling_note is None
    assert _audit_tutup(db_session, fid) == []
    baru = db_session.get(IngestFailure, r.json()["failure_id"])
    assert baru.follow_up_status == StatusTindakLanjut.belum_ditangani


def test_t06_perlu_koreksi_bukan_terindeks_tidak_ditutup(client, db_session, dokumen):
    doc_id = dokumen[0]
    fid = _gagal_lalu_retry(client, db_session, doc_id)
    payload = dict(HASIL_BAIK, confidence={"title": 0.1, "regulation_number": 0.95})

    data = _kirim_hasil(client, doc_id, payload)
    assert data["status"] == "perlu_koreksi"

    f = db_session.get(IngestFailure, fid)
    db_session.refresh(f)
    assert f.follow_up_status == StatusTindakLanjut.diproses_ulang
    assert _audit_tutup(db_session, fid) == []


def test_t07_bisa_dibedakan_dari_diabaikan_manual_dan_duplikat(client, db_session, dokumen):
    doc_a, doc_b = dokumen
    fid_otomatis = _gagal_lalu_retry(client, db_session, doc_a)
    _kirim_hasil(client, doc_a)

    # 'diabaikan' manual lewat API: audit UPDATE_FAILURE tanpa alasan_tutup
    fid_manual = _kegagalan_lain(db_session, doc_b, StatusTindakLanjut.belum_ditangani)
    rm = client.patch(f"/api/v1/ingest/failures/{fid_manual}",
                      json={"follow_up_status": "diabaikan", "handling_note": "abaikan manual"})
    assert rm.status_code == 200, rm.text

    # 'diabaikan' karena duplikat (pola record_duplicate): reason_code duplikat, tanpa audit penutupan
    dup = IngestFailure(
        job_id=_job_sistem(db_session), original_filename="kembar.pdf", failure_type=JenisKegagalan.duplikat,
        reason_code="duplikat", message="rekaan", is_retryable=False, file_hash="hash_rekaan_dup",
        file_size_bytes=1, duplicate_of_document_id=doc_b, ingest_options={},
        follow_up_status=StatusTindakLanjut.diabaikan,
    )
    db_session.add(dup)
    db_session.commit()
    fid_dup = dup.id

    a_oto = _audit_tutup(db_session, fid_otomatis)
    assert len(a_oto) == 1 and a_oto[0].detail["alasan_tutup"] == "ekstraksi_ulang_berhasil"

    a_manual = db_session.query(AuditLog).filter(
        AuditLog.action == "UPDATE_FAILURE", AuditLog.target_resource == f"ingest_failure:{fid_manual}"
    ).all()
    assert len(a_manual) == 1 and "alasan_tutup" not in a_manual[0].detail
    assert _audit_tutup(db_session, fid_dup) == []

    f_oto = db_session.get(IngestFailure, fid_otomatis)
    f_dup = db_session.get(IngestFailure, fid_dup)
    assert f_oto.reason_code != "duplikat" and f_dup.reason_code == "duplikat"
    assert f_oto.handling_note == CATATAN_TUTUP_EKSTRAKSI_BERHASIL != f_dup.handling_note
