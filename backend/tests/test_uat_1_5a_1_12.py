"""
tests/test_uat_1_5a_1_12.py
UAT 1.5a: setelah penarikan, last_run_message sumber tetap memuat rincian baru/sudah ada/mungkin ada sesi pindai
           (dulu ditimpa "Dipindai: N halaman, M PDF. Ditarik (...)" tanpa rincian).
UAT 1.12 (BE): match_document kandidat "Sudah Ada" kini membawa metadata dokumen KB
           (regulation_type, bidang, release_date, regulation_year, status_keberlakuan), dari joinedload yang sama.
Aturan akses match_document tidak berubah: endpoint kandidat dijaga SUMBER_KELOLA; field baru ikut aturan itu.
Data rekaan; tanpa jaringan (crawler ditiru).
"""
import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import jwt
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers.base import FetchedFile
from app.models.document import Document
from app.models.enums import (
    JenisSumber,
    KlasifikasiAkses,
    PeranDokumen,
    StatusKandidat,
    StatusKeberlakuan,
    StatusPemrosesan,
    StatusPindai,
    TujuanTarik,
)
from app.models.scan_candidate import ScanCandidate
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource
from app.models.user import User
from app.routers.auth import ALGORITHM
from app.services.scan_service import ScanService
from app.services.storage_service import StorageService
from tests.conftest import make_pdf


def _kandidat(sess_id: int, nama: str, **kw) -> ScanCandidate:
    url = f"https://contoh-rekaan.go.id/{nama}"
    return ScanCandidate(scan_id=sess_id, url=url, url_hash=hashlib.sha256(url.encode()).hexdigest(),
                         filename=nama, **kw)


def _dokumen_kb(db: Session, akses=KlasifikasiAkses.publik) -> Document:
    d = Document(
        title="POJK Rekaan tentang Uji Metadata",
        regulation_number="POJK 11 Tahun 2022",
        regulation_type="POJK",
        bidang="Perbankan",
        release_date=date(2022, 7, 7),
        regulation_year=2022,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        file_path_pdf="kb/rekaan_112.pdf",
        file_hash=f"hash_rekaan_112_{akses.value}",
        file_size_bytes=10,
        access_classification=akses,
        document_role=PeranDokumen.corpus_eksisting,
        processing_status=StatusPemrosesan.terindeks,
    )
    db.add(d)
    db.flush()
    return d


def _sesi_kandidat(db: Session, akses=KlasifikasiAkses.publik):
    src = ScrapingSource(name=f"Folder Rekaan 1.12 {akses.value}", url=f"/app/sources/rekaan_112_{akses.value}",
                         source_type=JenisSumber.folder_lokal)
    db.add(src)
    db.flush()
    sess = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode="folder_lokal",
                       status=StatusPindai.siap_dipilih)
    db.add(sess)
    db.flush()
    doc = _dokumen_kb(db, akses)
    ada = _kandidat(sess.id, "sudah_ada.pdf", match_status=StatusKandidat.sudah_ada, match_document_id=doc.id)
    baru = _kandidat(sess.id, "baru.pdf", match_status=StatusKandidat.baru, selected=True)
    db.add_all([ada, baru])
    db.commit()
    return sess, doc


# ---------------------------------------------------------------------------
# 1.5a
# ---------------------------------------------------------------------------

def test_a01_pesan_setelah_penarikan_memuat_rincian_dan_ringkasan_tarik(db_session: Session, tmp_path: Path):
    storage = StorageService(base_path=str(tmp_path))
    src = ScrapingSource(name="Sumber Rekaan 1.5a", source_type=JenisSumber.situs_web,
                         url="https://contoh-rekaan.go.id/regulasi")
    db_session.add(src)
    db_session.flush()
    sess = ScanSession(source_id=src.id, start_url=src.url, status=StatusPindai.siap_dipilih,
                       pages_visited=2, candidates_total=57, candidates_new=40, candidates_existing=15,
                       candidates_uncertain=2)
    db_session.add(sess)
    db_session.flush()
    cand = _kandidat(sess.id, "a01.pdf", match_status=StatusKandidat.baru, selected=True,
                     document_title="Regulasi Rekaan A01")
    db_session.add(cand)
    db_session.commit()

    crawler = MagicMock()
    crawler.fetch.return_value = FetchedFile(filename="a01.pdf", content=make_pdf("Isi rekaan A01"),
                                             content_type="application/pdf", final_url=cand.url)
    svc = ScanService(db=db_session)
    svc.start_pull(scan_id=sess.id, destination=TujuanTarik.knowledge_base)
    with patch("app.services.scan_service.get_storage_service", return_value=storage), \
         patch("app.services.scan_service.get_crawler", return_value=crawler):
        svc.execute_pull(sess.id)

    db_session.expire_all()
    src = db_session.get(ScrapingSource, src.id)
    assert src.last_run_message == (
        "Dipindai: 2 halaman, 57 PDF (baru 40, sudah ada 15, mungkin ada 2). "
        "Ditarik (knowledge_base): 1 berhasil, 0 duplikat, 0 gagal."
    )


# ---------------------------------------------------------------------------
# 1.12
# ---------------------------------------------------------------------------

def test_b01_sudah_ada_membawa_metadata_kb_baru_null(client, db_session: Session):
    sess, doc = _sesi_kandidat(db_session)
    res = client.get(f"/api/v1/scans/{sess.id}/candidates")
    assert res.status_code == 200, res.text
    items = {c["filename"]: c for c in res.json()["items"]}

    md = items["sudah_ada.pdf"]["match_document"]
    assert md == {
        "id": doc.id,
        "title": "POJK Rekaan tentang Uji Metadata",
        "regulation_number": "POJK 11 Tahun 2022",
        "is_active": True,
        "access_classification": "publik",
        "document_role": "corpus_eksisting",
        "regulation_type": "POJK",
        "bidang": "Perbankan",
        "release_date": "2022-07-07",
        "regulation_year": 2022,
        "status_keberlakuan": "berlaku",
    }
    # field milik kandidat tidak diubah (tetap kosong)
    assert items["sudah_ada.pdf"]["regulation_type"] is None
    assert items["sudah_ada.pdf"]["bidang"] is None
    assert items["baru.pdf"]["match_document"] is None


def test_b02_field_baru_opsional_untuk_dokumen_kb_tanpa_metadata(client, db_session: Session):
    sess, doc = _sesi_kandidat(db_session)
    doc.regulation_number = None  # tahun diturunkan ulang dari nomor saat disimpan
    doc.regulation_type = None
    doc.bidang = None
    doc.release_date = None
    doc.regulation_year = None
    db_session.commit()
    res = client.get(f"/api/v1/scans/{sess.id}/candidates", params={"match_status": "sudah_ada"})
    md = res.json()["items"][0]["match_document"]
    assert md["regulation_type"] is None and md["bidang"] is None
    assert md["release_date"] is None and md["regulation_year"] is None


def _token(user: User) -> dict:
    tok = jwt.encode({"sub": user.username, "role": user.role,
                      "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                     settings.secret_key, algorithm=ALGORITHM)
    return {"Authorization": f"Bearer {tok}"}


def _akun(db: Session, nama: str, izin: list) -> User:
    u = User(username=nama, hashed_password="x", role="analis", izin_khusus=izin, is_active=True)
    db.add(u)
    db.commit()
    return u


def test_b03_aturan_akses_sama_dengan_match_document_lama(auth_client, db_session: Session):
    """Field baru mengikuti aturan match_document yang sudah ada: endpoint dijaga SUMBER_KELOLA, dan
    yang lolos penjaga melihat match_document (termasuk dokumen non-publik) seperti sebelumnya."""
    sess, doc = _sesi_kandidat(db_session, akses=KlasifikasiAkses.non_publik)
    pengelola = _akun(db_session, "pengelola_rekaan_112", ["SUMBER_KELOLA"])
    pembaca = _akun(db_session, "pembaca_rekaan_112", ["KB_BACA"])

    ditolak = auth_client.get(f"/api/v1/scans/{sess.id}/candidates", headers=_token(pembaca))
    assert ditolak.status_code == 403

    ok = auth_client.get(f"/api/v1/scans/{sess.id}/candidates", headers=_token(pengelola))
    assert ok.status_code == 200, ok.text
    md = next(c for c in ok.json()["items"] if c["filename"] == "sudah_ada.pdf")["match_document"]
    assert md["access_classification"] == "non_publik"
    assert md["title"] == doc.title  # perilaku lama
    assert md["regulation_type"] == "POJK" and md["bidang"] == "Perbankan"  # field baru: aturan yang sama
