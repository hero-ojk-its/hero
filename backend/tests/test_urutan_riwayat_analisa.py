"""
tests/test_urutan_riwayat_analisa.py
GET /api/v1/documents/{id}/analisa/riwayat: urut terbaru berdasarkan URUTAN PEMBUATAN (id), bukan created_at.

created_at = server_default now() = waktu AWAL transaksi Postgres. Permintaan yang menunggu layanan analisa
(transaksi dimulai sebelum memanggil ML) menyimpan run dengan cap waktu lebih awal daripada run yang sudah
disimpan permintaan lain sebelumnya. Data rekaan.
"""
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.models.analysis_run import AnalysisRun
from app.models.document import Document
from app.models.enums import (
    JenisAnalisa,
    KlasifikasiAkses,
    ModeAnalisa,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
)
from app.services.analysis_run_service import record_run
from tests.conftest import TestingSessionLocal


def _dok(db: Session) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title="POJK Rekaan Urutan Riwayat",
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_urutan_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
        full_text="Isi teks rekaan.",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _run(db: Session, document_id: int, sumber: str = "ml") -> int:
    run_id = record_run(
        db=db, document_id=document_id, kind=JenisAnalisa.analisa, mode_diminta=ModeAnalisa.deterministik,
        mode_dipakai=ModeAnalisa.deterministik, sumber=sumber, segar=False, params={"mode": "deterministik"},
        params_hash="hash-rekaan", source_fingerprint="sidik-rekaan", http_status=200,
    )
    assert run_id is not None
    return run_id


def _riwayat(client, document_id: int) -> list:
    resp = client.get(f"/api/v1/documents/{document_id}/analisa/riwayat")
    assert resp.status_code == 200, resp.text
    return [i["run_id"] for i in resp.json()["items"]]


def test_u01_created_at_tidak_urut_riwayat_tetap_menurut_pembuatan(client, db_session: Session):
    doc = _dok(db_session)
    r1, r2, r3 = (_run(db_session, doc.id) for _ in range(3))

    # Cap waktu sengaja tidak urut: run kedua paling awal, run pertama paling akhir.
    dasar = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    for rid, menit in ((r1, 30), (r2, 0), (r3, 10)):
        db_session.execute(update(AnalysisRun).where(AnalysisRun.id == rid).values(created_at=dasar + timedelta(minutes=menit)))
    db_session.commit()

    assert _riwayat(client, doc.id) == [r3, r2, r1]


def test_u02_transaksi_lebih_awal_menyimpan_belakangan(client, db_session: Session):
    """Mekanisme nyata: sesi A memulai transaksi (mis. sebelum menunggu layanan analisa), sesi B menyimpan run
    lebih dulu, lalu A menyimpan run-nya. created_at A < created_at B walau A dibuat belakangan."""
    doc_id = _dok(db_session).id
    db_session.commit()  # tutup transaksi B yang terbuka (refresh) agar transaksi B berikutnya dimulai setelah A
    sesi_a = TestingSessionLocal()
    try:
        sesi_a.execute(text("SELECT 1"))  # transaksi A dimulai -> now() A dibekukan di sini
        time.sleep(0.05)
        run_b = _run(db_session, doc_id, sumber="cache")  # disimpan lebih dulu (id lebih kecil)
        run_a = _run(sesi_a, doc_id)  # disimpan belakangan (id lebih besar), cap waktu = awal transaksi A
    finally:
        sesi_a.close()

    db_session.expire_all()
    waktu = {r.id: r.created_at for r in db_session.query(AnalysisRun).filter(AnalysisRun.document_id == doc_id)}
    assert run_a > run_b
    assert waktu[run_a] < waktu[run_b]  # urutan created_at terbalik terhadap urutan pembuatan

    # Riwayat: run terbaru (dibuat terakhir) lebih dulu
    assert _riwayat(client, doc_id) == [run_a, run_b]
