"""
tests/test_uat_1_5a_1_12.py
UAT 1.5a: setelah penarikan, last_run_message sumber tetap memuat rincian baru/sudah ada/mungkin ada sesi pindai
           (dulu ditimpa "Dipindai: N halaman, M PDF. Ditarik (...)" tanpa rincian).
UAT 1.12 (BE) — menyusul pada commit berikutnya:: match_document kandidat "Sudah Ada" kini membawa metadata dokumen KB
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
