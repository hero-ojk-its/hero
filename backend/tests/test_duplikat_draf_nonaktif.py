"""
tests/test_duplikat_draf_nonaktif.py
Temuan UAT Fase 3-4 No 1 (terkait Fase 1-2 No 9): unggah ulang draf yang pernah dinonaktifkan tidak boleh buntu.

Aturan duplikat berkas (hash + ukuran sama; constraint uq_documents_hash_size global) per peran/status:
1. draf -> draf NONAKTIF (unggah manual)     : draf lama diaktifkan kembali otomatis, hasil duplicate ke draf itu.
2. draf -> draf aktif                          : duplikat, pesan awam (Draft #id).
3. draf -> draf nonaktif duplikat identitas    : tidak diaktifkan, pesan jelas.
4. lintas peran (draf <-> KB)                  : ditolak, pesan menyebut peran + duplikat_peran.
5. KB -> KB nonaktif                           : tidak diaktifkan, pesan menyebut alasan.
6. Cek ulang race condition memakai logika yang sama.
Semua data rekaan.
"""
import hashlib
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import JenisJobIngest, KlasifikasiAkses, PeranDokumen
from app.services.audit_service import ACTIVATE_DOCUMENT, UPLOAD_DOCUMENT
from app.services.ingest_service import (
    ALASAN_AKTIVASI_OTOMATIS_DRAF,
    IngestItem,
    IngestOptions,
    IngestService,
)
from tests.conftest import make_pdf

UPLOAD_URL = "/api/v1/ingest/upload-pdf"


@pytest.fixture(autouse=True)
def _tanpa_validasi_isi(monkeypatch):
    # PDF rekaan tidak berisi teks regulasi; validasi isi tidak relevan untuk aturan duplikat.
    monkeypatch.setattr(settings, "validasi_isi_regulasi", False)


def _unggah(client: TestClient, pdf: bytes, peran: str, nama: str = "Agustus_03_in.pdf", **data_tambahan) -> dict:
    data = {"access_classification": "publik", "document_role": peran}
    data.update(data_tambahan)
    resp = client.post(
        UPLOAD_URL,
        files=[("files", (nama, io.BytesIO(pdf), "application/pdf"))],
        data=data,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["details"]) == 1
    return body


def _nonaktifkan(client: TestClient, doc_id: int, alasan: str = "Bersih-bersih data uji UAT") -> None:
    resp = client.put(f"/api/v1/documents/{doc_id}/active", json={"is_active": False, "reason": alasan})
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_active"] is False


def _ambil(db: Session, doc_id: int) -> Document:
    db.expire_all()
    return db.query(Document).filter(Document.id == doc_id).one()


def _jumlah_dokumen(db: Session) -> int:
    db.expire_all()
    return db.query(Document).count()


# ---------------------------------------------------------------------------
# 1. Draf nonaktif -> unggah ulang sebagai draf -> diaktifkan kembali
# ---------------------------------------------------------------------------
def test_draf_nonaktif_diunggah_ulang_diaktifkan_kembali(client: TestClient, db_session: Session):
    pdf = make_pdf("Draf rekaan D1 untuk uji unggah ulang")
    awal = _unggah(client, pdf, "draft_kajian")
    assert awal["details"][0]["status"] == "success"
    draf_id = awal["details"][0]["document_id"]

    _nonaktifkan(client, draf_id)
    assert client.get(f"/api/v1/documents/{draf_id}/analisa/riwayat").status_code == 404

    body = _unggah(client, pdf, "draft_kajian")
    d = body["details"][0]
    assert body["duplicate_count"] == 1
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["document_id"] == draf_id
    assert d["message"] == (
        f"Berkas ini sama dengan Draft #{draf_id} yang sebelumnya dinonaktifkan. "
        "Draft tersebut diaktifkan kembali; buka hasilnya untuk melanjutkan."
    )
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is True

    # Draf lama aktif lagi, kolom nonaktif dikosongkan, tidak ada baris baru
    doc = _ambil(db_session, draf_id)
    assert doc.is_active is True
    assert doc.deactivated_at is None
    assert doc.deactivated_reason is None
    assert doc.deactivated_by is None
    assert _jumlah_dokumen(db_session) == 1

    # Audit aktivasi tercatat dengan alasan otomatis
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == ACTIVATE_DOCUMENT, AuditLog.target_resource == f"document:{draf_id}")
        .all()
    )
    assert len(audit) == 1
    det = audit[0].detail
    assert det["reason"] == ALASAN_AKTIVASI_OTOMATIS_DRAF
    assert det["before"] == {"is_active": False}
    assert det["after"] == {"is_active": True}
    assert det["otomatis"] is True
    assert det["pemicu"] == "unggah_ulang_draf"
    assert det["alasan_nonaktif_sebelumnya"] == "Bersih-bersih data uji UAT"
    assert det["job_id"] == body["job_id"]

    # Audit UPLOAD_DOCUMENT duplikat memuat field aditif
    dup_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == UPLOAD_DOCUMENT, AuditLog.target_resource == f"document:{draf_id}")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert dup_audit.detail["hasil"] == "duplikat"
    assert dup_audit.detail["diaktifkan_kembali"] is True
    assert dup_audit.detail["duplikat_peran"] == "draft_kajian"

    # Halaman hasil draf bisa dibuka lagi
    resp = client.get(f"/api/v1/documents/{draf_id}/analisa/riwayat")
    assert resp.status_code == 200, resp.text


def test_draf_nonaktif_jalur_non_manual_tidak_diaktifkan(client: TestClient, db_session: Session):
    """Aktivasi otomatis hanya untuk unggah manual: job_type sinkron_folder lewat endpoint yang sama tidak mengaktifkan."""
    pdf = make_pdf("Draf rekaan D1b untuk uji jalur sinkron")
    draf_id = _unggah(client, pdf, "draft_kajian")["details"][0]["document_id"]
    _nonaktifkan(client, draf_id, "Salah unggah draf uji")

    d = _unggah(client, pdf, "draft_kajian", job_type="sinkron_folder")["details"][0]
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["diaktifkan_kembali"] is False
    assert d["duplikat_aktif"] is False
    assert d["message"] == (
        f"Berkas ini sama dengan Draft #{draf_id} yang dinonaktifkan (alasan: Salah unggah draf uji). "
        "Draft tersebut tidak diaktifkan otomatis; aktifkan kembali dari daftar dokumen bila diperlukan."
    )
    assert _ambil(db_session, draf_id).is_active is False
    assert db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).count() == 0


def test_draf_nonaktif_service_tanpa_flag_tidak_diaktifkan(db_session: Session, test_storage):
    """IngestService langsung (pola sinkron folder / tarik kandidat / coba ulang): flag bawaan False -> tidak diaktifkan."""
    pdf = make_pdf("Draf rekaan D1c untuk uji service")
    svc = IngestService(db_session, test_storage)
    opsi = IngestOptions(access_classification=KlasifikasiAkses.non_publik, document_role=PeranDokumen.draft_kajian)
    assert opsi.aktifkan_draf_nonaktif is False

    job = svc.start_job(JenisJobIngest.sinkron_folder, "uji", "system")
    r1 = svc.ingest_one(job, IngestItem(filename="d1c.pdf", content=pdf), opsi)
    assert r1.outcome.value == "success"
    doc = _ambil(db_session, r1.document_id)
    doc.is_active = False
    doc.deactivated_reason = "Nonaktif uji"
    db_session.commit()

    r2 = svc.ingest_one(job, IngestItem(filename="d1c.pdf", content=pdf), opsi)
    assert r2.outcome.value == "duplicate"
    assert r2.extra["diaktifkan_kembali"] is False
    assert _ambil(db_session, r1.document_id).is_active is False


# ---------------------------------------------------------------------------
# 2. Draf aktif -> unggah ulang -> perilaku lama
# ---------------------------------------------------------------------------
def test_draf_aktif_diunggah_ulang_perilaku_lama(client: TestClient, db_session: Session):
    pdf = make_pdf("Draf rekaan D2 aktif")
    draf_id = _unggah(client, pdf, "draft_kajian")["details"][0]["document_id"]

    d = _unggah(client, pdf, "draft_kajian")["details"][0]
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["document_id"] == draf_id
    assert d["message"] == (
        f"Berkas ini sama persis dengan Draft #{draf_id} (Agustus_03_in) yang sudah ada. "
        "Buka draft tersebut untuk melihat hasil analisanya."
    )
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is False
    assert db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).count() == 0


# ---------------------------------------------------------------------------
# 3. Draf nonaktif karena duplikat identitas -> tidak diaktifkan
# ---------------------------------------------------------------------------
def test_draf_nonaktif_duplikat_identitas_tidak_diaktifkan(client: TestClient, db_session: Session):
    pemenang = _unggah(client, make_pdf("Draf rekaan D3 pemenang"), "draft_kajian")["details"][0]["document_id"]

    pdf = make_pdf("Draf rekaan D3 kalah duplikat identitas")
    kalah = Document(
        title="Draf Rekaan D3 Kalah",
        file_path_pdf="pdf/_inbox/d3_kalah.pdf",
        file_hash=hashlib.sha256(pdf).hexdigest(),
        file_size_bytes=len(pdf),
        access_classification=KlasifikasiAkses.non_publik,
        document_role=PeranDokumen.draft_kajian,
        is_active=False,
        deactivated_reason="Duplikat identitas",
        duplicate_of_id=pemenang,
    )
    db_session.add(kalah)
    db_session.commit()
    kalah_id = kalah.id

    d = _unggah(client, pdf, "draft_kajian")["details"][0]
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == kalah_id
    assert d["diaktifkan_kembali"] is False
    assert d["duplikat_aktif"] is False
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["message"] == (
        f"Berkas ini sama dengan Draft #{kalah_id} yang dinonaktifkan karena terdeteksi duplikat identitas "
        f"dari dokumen #{pemenang}. Draft tersebut tidak diaktifkan otomatis; buka dokumen "
        f"#{pemenang}, atau minta Admin KB mengaktifkan kembali Draft #{kalah_id} bila memang diperlukan."
    )
    assert _ambil(db_session, kalah_id).is_active is False
    assert db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).count() == 0


# ---------------------------------------------------------------------------
# 4. Lintas peran
# ---------------------------------------------------------------------------
def test_lintas_peran_draf_ada_unggah_kb_ditolak(client: TestClient, db_session: Session):
    pdf = make_pdf("Draf rekaan D4 lintas peran")
    draf_id = _unggah(client, pdf, "draft_kajian", title="Draf Rekaan Lintas Peran")["details"][0]["document_id"]

    body = _unggah(client, pdf, "corpus_eksisting")
    d = body["details"][0]
    assert body["success_count"] == 0
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is False
    assert d["message"] == (
        f"Berkas ini sudah ada sebagai Draft Analisa #{draf_id} (Draf Rekaan Lintas Peran); tidak bisa sekaligus "
        "dimasukkan ke Knowledge Base. Buka draft tersebut dari menu Analisa Regulasi, atau unggah berkas versi "
        "resmi (berbeda) ke Knowledge Base."
    )
    doc = _ambil(db_session, draf_id)
    assert doc.document_role == PeranDokumen.draft_kajian
    assert _jumlah_dokumen(db_session) == 1


def test_lintas_peran_draf_nonaktif_unggah_kb_tidak_diaktifkan(client: TestClient, db_session: Session):
    pdf = make_pdf("Draf rekaan D4b lintas peran nonaktif")
    draf_id = _unggah(client, pdf, "draft_kajian", title="Draf Rekaan Nonaktif")["details"][0]["document_id"]
    _nonaktifkan(client, draf_id)

    d = _unggah(client, pdf, "corpus_eksisting")["details"][0]
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["duplikat_aktif"] is False
    assert d["diaktifkan_kembali"] is False
    assert "Draft tersebut saat ini nonaktif." in d["message"]
    assert _ambil(db_session, draf_id).is_active is False


def test_lintas_peran_kb_ada_unggah_draf_ditolak(client: TestClient, db_session: Session):
    pdf = make_pdf("Dokumen KB rekaan D4c")
    kb_id = _unggah(client, pdf, "corpus_eksisting", title="POJK Rekaan 99 Tahun 2026")["details"][0]["document_id"]

    d = _unggah(client, pdf, "draft_kajian")["details"][0]
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == kb_id
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is False
    assert d["message"] == (
        f"Berkas ini sudah ada di Knowledge Base sebagai dokumen #{kb_id} (POJK Rekaan 99 Tahun 2026). "
        "Untuk menganalisanya, buka dokumen tersebut dari Knowledge Base."
    )
    assert _ambil(db_session, kb_id).document_role == PeranDokumen.corpus_eksisting


def test_lintas_peran_kb_nonaktif_unggah_draf_tidak_diaktifkan(client: TestClient, db_session: Session):
    pdf = make_pdf("Dokumen KB rekaan D4d nonaktif")
    kb_id = _unggah(client, pdf, "corpus_eksisting", title="POJK Rekaan 98 Tahun 2026")["details"][0]["document_id"]
    _nonaktifkan(client, kb_id, "Bukan dokumen regulasi resmi")

    d = _unggah(client, pdf, "draft_kajian")["details"][0]
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["duplikat_aktif"] is False
    assert d["diaktifkan_kembali"] is False
    assert d["message"] == (
        f"Berkas ini sudah ada di Knowledge Base sebagai dokumen #{kb_id} (POJK Rekaan 98 Tahun 2026) yang "
        "dinonaktifkan (alasan: Bukan dokumen regulasi resmi). Aktifkan kembali dari Knowledge Base bila "
        "diperlukan, lalu buka dokumen tersebut untuk menganalisanya."
    )
    assert _ambil(db_session, kb_id).is_active is False


# ---------------------------------------------------------------------------
# 5. KB nonaktif -> unggah KB -> tidak diaktifkan
# ---------------------------------------------------------------------------
def test_kb_nonaktif_unggah_kb_tidak_diaktifkan(client: TestClient, db_session: Session):
    pdf = make_pdf("Dokumen KB rekaan D5")
    kb_id = _unggah(client, pdf, "corpus_eksisting", title="POJK Rekaan 97 Tahun 2026")["details"][0]["document_id"]
    _nonaktifkan(client, kb_id, "Salah unggah kurasi")

    d = _unggah(client, pdf, "corpus_eksisting")["details"][0]
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == kb_id
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["duplikat_aktif"] is False
    assert d["diaktifkan_kembali"] is False
    assert d["message"] == (
        f"Berkas ini sama dengan dokumen #{kb_id} (POJK Rekaan 97 Tahun 2026) di Knowledge Base yang dinonaktifkan "
        "(alasan: Salah unggah kurasi). Dokumen tersebut tidak diaktifkan otomatis; aktifkan kembali dari "
        "Knowledge Base bila diperlukan."
    )
    doc = _ambil(db_session, kb_id)
    assert doc.is_active is False
    assert doc.deactivated_reason == "Salah unggah kurasi"
    assert db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).count() == 0


def test_kb_aktif_unggah_kb_perilaku_lama(client: TestClient, db_session: Session):
    pdf = make_pdf("Dokumen KB rekaan D5b aktif")
    kb_id = _unggah(client, pdf, "corpus_eksisting", title="POJK Rekaan 96 Tahun 2026")["details"][0]["document_id"]

    d = _unggah(client, pdf, "corpus_eksisting")["details"][0]
    assert d["message"] == (
        f"Dokumen duplikat: hash SHA-256 dan ukuran {len(pdf)} byte "
        f"sama dengan dokumen ID {kb_id} (POJK Rekaan 96 Tahun 2026)."
    )
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["duplikat_aktif"] is True


# ---------------------------------------------------------------------------
# 6. Race condition: cek awal tidak menemukan, INSERT kena constraint, cek ulang memakai logika yang sama
# ---------------------------------------------------------------------------
def _simulasi_race(monkeypatch):
    asli = IngestService._cari_dokumen_hash_sama
    panggilan = {"n": 0}

    def palsu(self, fp):
        panggilan["n"] += 1
        if panggilan["n"] == 1:
            return None  # seolah dokumen lain belum masuk saat cek awal
        return asli(self, fp)

    monkeypatch.setattr(IngestService, "_cari_dokumen_hash_sama", palsu)
    return panggilan


def test_race_condition_draf_nonaktif_diaktifkan_kembali(client: TestClient, db_session: Session, monkeypatch):
    pdf = make_pdf("Draf rekaan D6 race")
    draf_id = _unggah(client, pdf, "draft_kajian")["details"][0]["document_id"]
    _nonaktifkan(client, draf_id)

    panggilan = _simulasi_race(monkeypatch)
    d = _unggah(client, pdf, "draft_kajian")["details"][0]
    assert panggilan["n"] == 2  # cek awal + cek ulang setelah IntegrityError
    assert d["status"] == "duplicate"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["diaktifkan_kembali"] is True
    assert d["duplikat_aktif"] is True
    assert d["message"].startswith(f"Berkas ini sama dengan Draft #{draf_id} yang sebelumnya dinonaktifkan.")
    assert _ambil(db_session, draf_id).is_active is True
    assert _jumlah_dokumen(db_session) == 1


def test_race_condition_lintas_peran_dan_perilaku_lama(client: TestClient, db_session: Session, monkeypatch):
    pdf_kb = make_pdf("Dokumen KB rekaan D6b race")
    kb_id = _unggah(client, pdf_kb, "corpus_eksisting", title="POJK Rekaan 95 Tahun 2026")["details"][0]["document_id"]
    pdf_draf = make_pdf("Draf rekaan D6c race aktif")
    draf_id = _unggah(client, pdf_draf, "draft_kajian")["details"][0]["document_id"]

    _simulasi_race(monkeypatch)
    d = _unggah(client, pdf_kb, "draft_kajian")["details"][0]
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["message"].startswith(f"Berkas ini sudah ada di Knowledge Base sebagai dokumen #{kb_id}")

    _simulasi_race(monkeypatch)
    d2 = _unggah(client, pdf_draf, "draft_kajian")["details"][0]
    assert d2["duplicate_of_document_id"] == draf_id
    assert d2["message"].startswith(f"Berkas ini sama persis dengan Draft #{draf_id}")
    assert d2["diaktifkan_kembali"] is False
