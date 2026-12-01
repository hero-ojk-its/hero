"""
tests/test_sinkron_folder_onedrive.py
UAT DPEA "Bebas 2" — Sinkronisasi Folder Lokal / OneDrive:
- Pesan 0 PDF sesuai jenis sumber (folder lokal / OneDrive); teks situs web (#260) tidak berubah.
- OneDrive: subfolder yang tidak ditelusuri karena kedalaman dihitung (`stats.subfolder_tidak_ditelusuri`);
  tautan privat yang dialihkan ke halaman masuk Microsoft dikenali.
- folder-options: `pdf_count` tanpa peduli huruf besar (aturan sama dengan list_pdf_files).
- Startup: sesi `antrian` non-push dipulihkan menjadi `gagal`.

TANPA jaringan: folder sementara di bawah akar yang di-monkeypatch; OneDrive memakai httpx.MockTransport / crawler tiruan.
"""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers.base import PdfCandidate, ScanResult
from app.crawlers.onedrive_share import PESAN_TAUTAN_TIDAK_PUBLIK, OneDriveShareCrawler
from app.models.enums import JenisSumber, StatusPindai
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource
from app.services.scan_service import (
    PESAN_SCAN_NOL_KANDIDAT,
    SARAN_NOL_ONEDRIVE,
    ScanService,
    pesan_scan_nol_kandidat,
    recover_stuck_scan_sessions,
)
from tests.conftest import make_pdf

# Teks #260 untuk situs web (harus sama persis).
PESAN_WEB_260 = (
    "Pemindaian selesai tetapi tidak menemukan dokumen PDF. Periksa alamat sumber "
    "(untuk regulasi OJK gunakan https://ojk.go.id/id/regulasi/default.aspx) atau naikkan kedalaman."
)
TIDAK_BERISI = "tidak berisi berkas PDF"
SHARE_URL = "https://contoh-rekaan.sharepoint.com/:f:/g/personal/analis_rekaan/AbCdEf"
SITE = "https://contoh-rekaan.sharepoint.com/personal/analis_rekaan"
ROOT_REL = "/personal/analis_rekaan/Documents/Regulasi Rekaan"


@pytest.fixture
def akar(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "akar_sumber"
    root.mkdir()
    monkeypatch.setattr(settings, "local_source_roots", str(root))
    return root


def _daftar_folder(client, folder: Path) -> int:
    resp = client.post("/api/v1/scraping-sources/", json={
        "name": f"Folder Rekaan {uuid.uuid4().hex[:6]}", "url": str(folder), "source_type": "folder_lokal",
    })
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _pindai(client, source_id: int) -> dict:
    resp = client.post("/api/v1/scans/?wait=true", json={"source_id": source_id})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _sumber(client, source_id: int) -> dict:
    return {s["id"]: s for s in client.get("/api/v1/scraping-sources/").json()}[source_id]


# ---------------------------------------------------------------------------
# A. Folder lokal
# ---------------------------------------------------------------------------

def test_s01_folder_kosong_pesan_tanpa_path_absolut(client, akar: Path):
    folder = akar / "peraturan" / "kosong"
    folder.mkdir(parents=True)
    (folder / "catatan_rekaan.docx").write_bytes(b"bukan pdf")
    (folder / "tabel_rekaan.xlsx").write_bytes(b"bukan pdf")
    (folder / "~$sementara.pdf").write_bytes(b"sementara")  # berkas sementara: tidak dihitung apa pun

    sid = _daftar_folder(client, folder)
    data = _pindai(client, sid)

    pesan = data["error_message"]
    assert data["status"] == "siap_dipilih"
    assert pesan.startswith("Pemindaian selesai tetapi tidak menemukan dokumen PDF.")
    assert "Folder 'peraturan/kosong' tidak berisi berkas PDF." in pesan
    assert "Tambahkan berkas PDF ke folder tersebut lalu pindai ulang." in pesan
    assert "Ada 2 berkas non-PDF yang diabaikan." in pesan
    for absolut in (str(akar), str(akar.resolve()), str(folder), str(folder.resolve())):
        assert absolut not in pesan
    assert "default.aspx" not in pesan

    src = _sumber(client, sid)
    assert src["last_run_status"] == "selesai"
    assert src["last_run_message"] == pesan


def test_s02_folder_akar_sendiri_dan_tanpa_non_pdf(client, akar: Path):
    sid = _daftar_folder(client, akar)
    pesan = _pindai(client, sid)["error_message"]
    assert f"Folder '{akar.name}' tidak berisi berkas PDF." in pesan
    assert "non-PDF" not in pesan


def test_s03_folder_berisi_pdf_perilaku_lama(client, akar: Path):
    folder = akar / "berisi"
    folder.mkdir()
    (folder / "POJK_1_2026_rekaan.pdf").write_bytes(make_pdf("Isi PDF rekaan S03"))
    sid = _daftar_folder(client, folder)
    data = _pindai(client, sid)
    assert data["status"] == "siap_dipilih"
    assert data["error_message"] is None
    src = _sumber(client, sid)
    assert src["last_run_message"] == "Dipindai folder lokal: 1 PDF (baru 1, sudah ada 0, mungkin ada 0)."


# ---------------------------------------------------------------------------
# C. folder-options: pdf_count tanpa peduli huruf besar
# ---------------------------------------------------------------------------

def test_s04_folder_options_pdf_count_tanpa_peduli_huruf_besar(client, akar: Path):
    campur = akar / "campur"
    campur.mkdir()
    (campur / "A.PDF").write_bytes(make_pdf("A rekaan"))
    (campur / "b.pdf").write_bytes(make_pdf("b rekaan"))
    (campur / "c.Pdf.txt").write_bytes(b"bukan pdf")
    (campur / "~$sementara.pdf").write_bytes(b"x")
    (campur / ".tersembunyi.pdf").write_bytes(b"x")
    anak = campur / "anak"
    anak.mkdir()
    (anak / "D.PdF").write_bytes(make_pdf("D rekaan"))

    items = {i["name"]: i for i in client.get("/api/v1/scraping-sources/folder-options").json()["items"]}
    assert items["campur"]["pdf_count"] == 2
    assert items["campur/anak"]["pdf_count"] == 1


# ---------------------------------------------------------------------------
# A/B. OneDrive (crawler tiruan di layanan)
# ---------------------------------------------------------------------------

class _CrawlerTiruan:
    def __init__(self, name="onedrive_share", kandidat=None, stats=None, errors=None):
        self.name = name
        self.kandidat = kandidat or []
        self.stats = stats or {}
        self.errors = errors or []

    def scan(self, url, depth, *, max_pages=200, max_candidates=5000, progress=None, should_cancel=None):
        return ScanResult(candidates=self.kandidat, pages_visited=1, errors=self.errors, stats=self.stats)


def _jalankan(db: Session, monkeypatch, crawler, *, jenis=JenisSumber.onedrive_public, url=SHARE_URL, depth=1):
    src = ScrapingSource(name=f"Sumber Rekaan {uuid.uuid4().hex[:6]}", url=url, source_type=jenis)
    db.add(src)
    db.flush()
    sess = ScanSession(source_id=src.id, start_url=url, crawl_depth=depth, mode="simple_http",
                       status=StatusPindai.antrian, stats={"max_pages": 10})
    db.add(sess)
    db.commit()
    monkeypatch.setattr("app.services.scan_service.get_crawler", lambda *a, **k: crawler)
    ScanService(db).execute_scan(sess.id)
    db.expire_all()
    sess = db.query(ScanSession).filter(ScanSession.id == sess.id).one()
    src = db.query(ScrapingSource).filter(ScrapingSource.id == src.id).one()
    return sess, src


def test_s05_onedrive_nol_kandidat_saran_onedrive(db_session: Session, monkeypatch):
    sess, src = _jalankan(db_session, monkeypatch, _CrawlerTiruan(errors=["HTTP 403 saat membaca berkas di /rekaan."]))
    assert sess.status == StatusPindai.siap_dipilih
    assert sess.error_message == (
        "Pemindaian selesai tetapi tidak menemukan dokumen PDF. " + SARAN_NOL_ONEDRIVE
        + " Keterangan pemindai: HTTP 403 saat membaca berkas di /rekaan."
    )
    assert "Siapa pun yang memiliki tautan" in sess.error_message
    assert "default.aspx" not in sess.error_message and "OJK" not in sess.error_message
    assert src.last_run_status == "selesai" and src.last_run_message == sess.error_message


def test_s06_onedrive_subfolder_terlewat_nol_kandidat(db_session: Session, monkeypatch):
    crawler = _CrawlerTiruan(stats={"subfolder_tidak_ditelusuri": 2, "kedalaman_maks": 1})
    sess, src = _jalankan(db_session, monkeypatch, crawler)
    assert "Ada 2 subfolder yang tidak ditelusuri karena kedalaman = 1." in sess.error_message
    assert sess.stats["subfolder_tidak_ditelusuri"] == 2
    assert src.last_run_message == sess.error_message


def test_s07_onedrive_subfolder_terlewat_ada_kandidat(db_session: Session, monkeypatch):
    kandidat = [PdfCandidate(url=f"{SITE}/_layouts/15/download.aspx?SourceUrl=a{i}.pdf", filename=f"a{i}.pdf")
                for i in range(2)]
    crawler = _CrawlerTiruan(kandidat=kandidat, stats={"subfolder_tidak_ditelusuri": 3, "kedalaman_maks": 1})
    sess, src = _jalankan(db_session, monkeypatch, crawler)
    assert sess.status == StatusPindai.siap_dipilih
    assert sess.error_message is None
    assert src.last_run_message == (
        "Dipindai: 1 halaman, 2 PDF (baru 2, sudah ada 0, mungkin ada 0). "
        "Ada 3 subfolder yang tidak ditelusuri karena kedalaman = 1."
    )


def test_s08_onedrive_tanpa_subfolder_terlewat_pesan_lama(db_session: Session, monkeypatch):
    kandidat = [PdfCandidate(url=f"{SITE}/_layouts/15/download.aspx?SourceUrl=z.pdf", filename="z.pdf")]
    sess, src = _jalankan(db_session, monkeypatch, _CrawlerTiruan(kandidat=kandidat, stats={"subfolder_tidak_ditelusuri": 0}))
    assert sess.error_message is None
    assert src.last_run_message == "Dipindai: 1 halaman, 1 PDF (baru 1, sudah ada 0, mungkin ada 0)."


# ---------------------------------------------------------------------------
# Situs web: teks #260 tidak berubah
# ---------------------------------------------------------------------------

def test_s09_situs_web_teks_sama_dengan_260(db_session: Session, monkeypatch):
    assert PESAN_SCAN_NOL_KANDIDAT == PESAN_WEB_260
    assert pesan_scan_nol_kandidat(None, "https://contoh.go.id/", "https://contoh.go.id/") == PESAN_WEB_260
    assert pesan_scan_nol_kandidat(None, "u", "u", jenis_sumber=JenisSumber.situs_web) == PESAN_WEB_260

    sess, src = _jalankan(db_session, monkeypatch, _CrawlerTiruan(name="generic_html"),
                          jenis=JenisSumber.situs_web, url="https://contoh-rekaan.go.id/kosong/")
    assert sess.error_message == PESAN_WEB_260
    assert src.last_run_message == PESAN_WEB_260


# ---------------------------------------------------------------------------
# A.3 / B. OneDriveShareCrawler dengan httpx.MockTransport
# ---------------------------------------------------------------------------

def _crawler_onedrive(monkeypatch, routes: dict, akhir_share: str = None):
    """routes: potongan path API -> daftar results. Tautan berbagi dialihkan ke onedrive.aspx (atau `akhir_share`)."""
    panggilan = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = unquote(str(request.url))
        panggilan.append(url)
        if url.startswith(SHARE_URL):
            tujuan = akhir_share or f"{SITE}/_layouts/15/onedrive.aspx?id={ROOT_REL.replace(' ', '%20')}"
            return httpx.Response(302, headers={"Location": tujuan})
        if "login.microsoftonline.com" in url or "onedrive.aspx" in url:
            return httpx.Response(200, text="<html>halaman rekaan</html>")
        for kunci, hasil in routes.items():
            if kunci in url:
                return httpx.Response(200, json={"d": {"results": hasil}})
        return httpx.Response(200, json={"d": {"results": []}})

    klien_asli = httpx.Client
    monkeypatch.setattr("app.crawlers.onedrive_share.httpx.Client",
                        lambda **kw: klien_asli(transport=httpx.MockTransport(handler)))
    return OneDriveShareCrawler(allow_private=True, delay_seconds=0), panggilan


_ROOT_KEY = "Regulasi Rekaan')"
_RUTE = {
    f"{_ROOT_KEY}/Files": [{"Name": "POJK_2_2026_rekaan.pdf", "ServerRelativeUrl": f"{ROOT_REL}/POJK_2_2026_rekaan.pdf", "Length": "100"}],
    f"{_ROOT_KEY}/Folders": [
        {"Name": "Sub A", "ServerRelativeUrl": f"{ROOT_REL}/Sub A"},
        {"Name": "Sub B", "ServerRelativeUrl": f"{ROOT_REL}/Sub B"},
        {"Name": "Forms", "ServerRelativeUrl": f"{ROOT_REL}/Forms"},  # folder sistem: tidak dihitung
    ],
    "Sub A')/Files": [{"Name": "SEOJK_3_2026_rekaan.pdf", "ServerRelativeUrl": f"{ROOT_REL}/Sub A/SEOJK_3_2026_rekaan.pdf", "Length": "50"}],
}


def test_s10_crawler_kedalaman_1_hitung_subfolder_tanpa_membuka(monkeypatch):
    crawler, panggilan = _crawler_onedrive(monkeypatch, _RUTE)
    res = crawler.scan(SHARE_URL, depth=1)
    assert [c.filename for c in res.candidates] == ["POJK_2_2026_rekaan.pdf"]
    assert res.stats["subfolder_tidak_ditelusuri"] == 2
    assert res.stats["kedalaman_maks"] == 1
    # isi subfolder tidak dibuka; /Folders akar dipanggil sekali hanya untuk menghitung
    assert not any("Sub A" in u for u in panggilan)
    assert sum(1 for u in panggilan if u.endswith("/Folders")) == 1
    assert res.stats["requests_made"] == crawler.requests_count == 3  # tautan berbagi + /Files + /Folders


def test_s11_crawler_kedalaman_2_menelusuri_subfolder(monkeypatch):
    crawler, _ = _crawler_onedrive(monkeypatch, _RUTE)
    res = crawler.scan(SHARE_URL, depth=2)
    assert sorted(c.filename for c in res.candidates) == ["POJK_2_2026_rekaan.pdf", "SEOJK_3_2026_rekaan.pdf"]
    assert res.stats["subfolder_tidak_ditelusuri"] == 0


def test_s12_tautan_privat_ke_halaman_masuk(monkeypatch, db_session: Session):
    crawler, _ = _crawler_onedrive(
        monkeypatch, _RUTE, akhir_share="https://login.microsoftonline.com/common/oauth2/authorize?rekaan=1"
    )
    res = crawler.scan(SHARE_URL, depth=1)
    assert res.candidates == []
    assert res.errors == [PESAN_TAUTAN_TIDAK_PUBLIK]
    assert "tidak publik" in res.errors[0]

    # alur layanan: pesan OneDrive + keterangan tautan tidak publik
    sess, _src = _jalankan(db_session, monkeypatch, crawler)
    assert sess.status == StatusPindai.siap_dipilih
    assert SARAN_NOL_ONEDRIVE in sess.error_message
    assert "Keterangan pemindai: Tautan OneDrive tidak publik atau sudah kedaluwarsa" in sess.error_message


# ---------------------------------------------------------------------------
# D. Pemulihan sesi antrian saat startup
# ---------------------------------------------------------------------------

def _sesi(db: Session, status: StatusPindai, mode: str = "simple_http", **kw) -> tuple:
    src = ScrapingSource(name=f"Sumber Pulih {uuid.uuid4().hex[:6]}", url=f"https://pulih-{uuid.uuid4().hex[:6]}.go.id/",
                         source_type=JenisSumber.situs_web, last_run_status="berjalan")
    db.add(src)
    db.flush()
    s = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode=mode, status=status, errors=[], **kw)
    db.add(s)
    db.commit()
    return s, src


def test_s13_startup_memulihkan_antrian_non_push(db_session: Session):
    antrian, src_antrian = _sesi(db_session, StatusPindai.antrian)
    push, src_push = _sesi(db_session, StatusPindai.antrian, mode="push")

    assert recover_stuck_scan_sessions(db_session, stuck_minutes=360, is_startup=True) >= 1
    db_session.expire_all()

    antrian = db_session.query(ScanSession).filter(ScanSession.id == antrian.id).one()
    assert antrian.status == StatusPindai.gagal
    assert antrian.error_message == "Dihentikan karena server dimulai ulang."
    assert antrian.finished_at is not None
    src_antrian = db_session.query(ScrapingSource).filter(ScrapingSource.id == src_antrian.id).one()
    assert src_antrian.last_run_status == "gagal"
    assert src_antrian.last_run_message == "Dihentikan karena server dimulai ulang."

    # antrian mode push menunggu crawler eksternal: tidak disentuh
    push = db_session.query(ScanSession).filter(ScanSession.id == push.id).one()
    assert push.status == StatusPindai.antrian and push.error_message is None


def test_s14_pemulihan_berkala_tidak_menyentuh_antrian(db_session: Session):
    baru, _ = _sesi(db_session, StatusPindai.antrian)
    lama, _ = _sesi(db_session, StatusPindai.antrian,
                    created_at=datetime.now(timezone.utc) - timedelta(minutes=600))
    recover_stuck_scan_sessions(db_session, stuck_minutes=15, is_startup=False)
    db_session.expire_all()
    for s in (baru, lama):
        assert db_session.query(ScanSession).filter(ScanSession.id == s.id).one().status == StatusPindai.antrian
