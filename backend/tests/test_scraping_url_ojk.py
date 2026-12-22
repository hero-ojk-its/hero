"""
tests/test_scraping_url_ojk.py
Temuan UAT DPEA (Weekly #11): URL sumber OJK `/id/regulasi/` atau `/id/regulasi/*` menghasilkan 0 dokumen dengan status
"Siap Dipilih" tanpa penjelasan, dan alasan gagal pindai JDIH tidak terbaca.
- Normalisasi URL sumber (url_utils.normalisasi_url_sumber) saat sumber disimpan dan saat scan dimulai.
- Scan 0 kandidat: status tetap siap_dipilih + pesan di error_message sesi dan last_run_message sumber.
- Scan gagal karena exception crawler: pesan yang bisa dipahami (tanpa traceback).
- JDIH: jawaban API non-200 berulang kini tercatat di `errors`.

TANPA jaringan: DNS ditiru (getaddrinfo), crawler ditiru, JDIH memakai httpx.MockTransport. Data rekaan.
"""
import socket
import uuid

import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers.base import BlockedUrlError, PdfCandidate, ScanResult
from app.crawlers.jdih_api import JdihApiCrawler
from app.crawlers.registry import detect_adapter_from_url
from app.crawlers.url_utils import (
    CATATAN_URL_BINTANG,
    CATATAN_URL_REGULASI_OJK,
    URL_DAFTAR_REGULASI_OJK,
    guard_url,
    normalisasi_url_sumber,
)
from app.models.enums import JenisSumber, StatusPindai
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource
from app.services.scan_service import ScanService

DEFAULT_ASPX = "https://ojk.go.id/id/regulasi/default.aspx"
PESAN_NOL = "tidak menemukan dokumen PDF"


@pytest.fixture
def dns_tiruan(monkeypatch):
    """Semua host di-resolve ke IP publik rekaan: guard_url tetap memeriksa IP, tanpa DNS sungguhan."""
    def _getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr("app.crawlers.url_utils.socket.getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(settings, "crawl_allow_private_networks", False)


class _CrawlerTiruan:
    """Mencatat argumen get_crawler/scan; mengembalikan kandidat tetap atau melempar galat."""

    name = "tiruan"

    def __init__(self, kandidat=None, errors=None, blocked=False, galat=None):
        self.kandidat = kandidat or []
        self.errors = errors or []
        self.blocked = blocked
        self.galat = galat
        self.url_get_crawler = None
        self.url_scan = None

    def scan(self, url, depth, *, max_pages=200, max_candidates=5000, progress=None, should_cancel=None):
        self.url_scan = url
        if self.galat is not None:
            raise self.galat
        return ScanResult(candidates=self.kandidat, pages_visited=1, errors=self.errors,
                          blocked=self.blocked, stats={"pages_visited": 1})


def _pasang_crawler(monkeypatch, crawler: _CrawlerTiruan) -> _CrawlerTiruan:
    def _get_crawler(settings_, source_url=None, crawler_adapter=None):
        crawler.url_get_crawler = source_url
        return crawler
    monkeypatch.setattr("app.services.scan_service.get_crawler", _get_crawler)
    return crawler


def _sumber_db(db: Session, url: str) -> ScrapingSource:
    """Sumber lama yang tersimpan langsung di DB (sebelum normalisasi saat simpan ada)."""
    src = ScrapingSource(name=f"Sumber Rekaan {uuid.uuid4().hex[:6]}", url=url,
                         source_type=JenisSumber.situs_web, crawl_depth=1)
    db.add(src)
    db.commit()
    db.refresh(src)
    return src


def _jalankan_langsung(db: Session, monkeypatch, url: str, crawler: _CrawlerTiruan, stats=None) -> ScanSession:
    """Pola tests/test_scan_save_robust.py: sesi antrian dibuat langsung, lalu execute_scan."""
    src = _sumber_db(db, url)
    sess = ScanSession(source_id=src.id, start_url=url, crawl_depth=1, mode="simple_http",
                       status=StatusPindai.antrian, stats=stats or {"max_pages": 1})
    db.add(sess)
    db.commit()
    _pasang_crawler(monkeypatch, crawler)
    ScanService(db).execute_scan(sess.id)
    db.expire_all()
    return db.query(ScanSession).filter(ScanSession.id == sess.id).one()


def _kandidat(n: int = 2) -> list:
    return [PdfCandidate(url=f"https://ojk.go.id/id/regulasi/Documents/rekaan-{i}.pdf", filename=f"rekaan-{i}.pdf")
            for i in range(n)]


# ---------------------------------------------------------------------------
# A. Normalisasi URL
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "https://ojk.go.id/id/regulasi",
    "https://ojk.go.id/id/regulasi/",
    "https://ojk.go.id/id/regulasi/*",
    "https://ojk.go.id/ID/Regulasi/",
    "https://www.ojk.go.id/id/regulasi/",
    "http://ojk.go.id/id/regulasi/*",
    "  https://ojk.go.id/id/regulasi/  ",
])
def test_u01_halaman_regulasi_ojk_diarahkan_ke_default_aspx(url):
    hasil, catatan = normalisasi_url_sumber(url)
    assert hasil == DEFAULT_ASPX == URL_DAFTAR_REGULASI_OJK
    assert catatan == CATATAN_URL_REGULASI_OJK == "URL diarahkan ke halaman daftar regulasi (default.aspx)"
    assert detect_adapter_from_url(hasil) == "sharepoint_postback"


@pytest.mark.parametrize("url", [
    "https://ojk.go.id/id/regulasi/default.aspx",
    "https://ojk.go.id/id/regulasi/Pages/POJK-Rekaan-12-2026.aspx",
    "https://ojk.go.id/id/regulasi/otoritas-jasa-keuangan/peraturan-ojk/Pages/rekaan.aspx",
    "https://jdih.ojk.go.id",
    "https://contoh.go.id/regulasi/",
    "https://contoh.go.id/a?x=1*",
    "https://ojk.go.id/id/berita-dan-kegiatan/",
])
def test_u02_url_lain_tidak_berubah(url):
    assert normalisasi_url_sumber(url) == (url, None)


@pytest.mark.parametrize("url, harap", [
    ("https://contoh.go.id/dokumen/*", "https://contoh.go.id/dokumen/"),
    ("https://contoh.go.id/*", "https://contoh.go.id/"),
    ("https://contoh.go.id/dokumen*", "https://contoh.go.id/dokumen"),
    ("https://contoh.go.id/dokumen/**", "https://contoh.go.id/dokumen/"),
])
def test_u03_bintang_dibuang_di_situs_lain(url, harap):
    assert normalisasi_url_sumber(url) == (harap, CATATAN_URL_BINTANG)


def test_u04_hasil_lolos_guard_url_dan_adapter(dns_tiruan):
    for url in ("https://ojk.go.id/id/regulasi/*", "https://ojk.go.id/id/regulasi/"):
        hasil, _ = normalisasi_url_sumber(url)
        guard_url(hasil, allow_private=False)  # tidak melempar
        assert detect_adapter_from_url(hasil) == "sharepoint_postback"
    assert normalisasi_url_sumber(None) == (None, None)
    assert normalisasi_url_sumber("") == ("", None)


# ---------------------------------------------------------------------------
# A.2 Simpan / ubah sumber
# ---------------------------------------------------------------------------

def test_u05_simpan_dan_ubah_sumber_dinormalisasi(client, db_session: Session, dns_tiruan):
    resp = client.post("/api/v1/scraping-sources/", json={
        "name": "Regulasi OJK Rekaan U05", "url": "https://ojk.go.id/id/regulasi/",
        "source_type": "situs_web", "crawl_depth": 1,
    })
    assert resp.status_code == 201, resp.text
    assert resp.json()["url"] == DEFAULT_ASPX
    sid = resp.json()["id"]

    # URL yang sama dalam bentuk lain dianggap duplikat (sudah default.aspx)
    dup = client.post("/api/v1/scraping-sources/", json={
        "name": "Regulasi OJK Rekaan U05 Kembar", "url": "https://ojk.go.id/id/regulasi",
        "source_type": "situs_web", "crawl_depth": 1,
    })
    assert dup.status_code == 400
    assert "sudah terdaftar" in dup.json()["detail"]

    # ubah ke situs lain berakhiran `*` tanpa garis miring -> bintang dibuang
    ubah = client.patch(f"/api/v1/scraping-sources/{sid}", json={"url": "https://contoh-rekaan.go.id/dokumen*"})
    assert ubah.status_code == 200, ubah.text
    assert ubah.json()["url"] == "https://contoh-rekaan.go.id/dokumen"

    # UAT 1.10 opsi A-1a: akhiran `/*` disimpan apa adanya
    ubah = client.patch(f"/api/v1/scraping-sources/{sid}", json={"url": "https://contoh-rekaan.go.id/dokumen/*"})
    assert ubah.status_code == 200, ubah.text
    assert ubah.json()["url"] == "https://contoh-rekaan.go.id/dokumen/*"

    # URL yang sudah benar tidak berubah
    ubah = client.patch(f"/api/v1/scraping-sources/{sid}", json={"url": "https://ojk.go.id/id/regulasi/default.aspx"})
    assert ubah.status_code == 200
    assert ubah.json()["url"] == DEFAULT_ASPX


# ---------------------------------------------------------------------------
# A.2 Scan sumber lama
# ---------------------------------------------------------------------------

def test_u06_scan_sumber_lama_memakai_default_aspx(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _sumber_db(db_session, "https://ojk.go.id/id/regulasi/")
    crawler = _pasang_crawler(monkeypatch, _CrawlerTiruan(kandidat=_kandidat(3)))

    resp = client.post("/api/v1/scans/?wait=true", json={"source_id": src.id, "crawl_depth": 1})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "siap_dipilih"
    assert data["start_url"] == DEFAULT_ASPX
    assert crawler.url_get_crawler == DEFAULT_ASPX
    assert crawler.url_scan == DEFAULT_ASPX
    assert data["stats"]["catatan_url"] == CATATAN_URL_REGULASI_OJK
    # kandidat > 0: tanpa pesan 0 kandidat
    assert data["error_message"] is None

    # URL tersimpan di DB tidak diubah
    db_session.expire_all()
    src_db = db_session.query(ScrapingSource).filter(ScrapingSource.id == src.id).one()
    assert src_db.url == "https://ojk.go.id/id/regulasi/"
    assert src_db.last_run_status == "selesai"
    assert src_db.last_run_message.startswith("Dipindai: 1 halaman, 3 PDF")


def test_u07_scan_sumber_benar_tanpa_catatan(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _sumber_db(db_session, DEFAULT_ASPX)
    crawler = _pasang_crawler(monkeypatch, _CrawlerTiruan(kandidat=_kandidat(1)))
    data = client.post("/api/v1/scans/?wait=true", json={"source_id": src.id, "crawl_depth": 1}).json()
    assert data["start_url"] == DEFAULT_ASPX and crawler.url_scan == DEFAULT_ASPX
    assert "catatan_url" not in (data["stats"] or {})
    assert data["error_message"] is None


# ---------------------------------------------------------------------------
# B. Scan 0 kandidat
# ---------------------------------------------------------------------------

def test_u08_nol_kandidat_siap_dipilih_dengan_pesan(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _sumber_db(db_session, "https://contoh-rekaan.go.id/kosong/")
    _pasang_crawler(monkeypatch, _CrawlerTiruan(kandidat=[]))

    data = client.post("/api/v1/scans/?wait=true", json={"source_id": src.id, "crawl_depth": 1}).json()
    assert data["status"] == "siap_dipilih"
    assert PESAN_NOL in data["error_message"]
    assert data["error_message"].startswith("Pemindaian selesai tetapi tidak menemukan dokumen PDF.")
    assert DEFAULT_ASPX in data["error_message"] and "naikkan kedalaman" in data["error_message"]
    assert "Catatan:" not in data["error_message"]

    resp = client.get(f"/api/v1/scans/{data['id']}")
    assert resp.status_code == 200 and PESAN_NOL in resp.json()["error_message"]
    sumber = {s["id"]: s for s in client.get("/api/v1/scraping-sources/").json()}[src.id]
    assert sumber["last_run_status"] == "selesai"
    assert PESAN_NOL in sumber["last_run_message"]


def test_u09_nol_kandidat_url_dinormalisasi_dan_galat_crawler(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _sumber_db(db_session, "https://ojk.go.id/id/regulasi/*")
    _pasang_crawler(monkeypatch, _CrawlerTiruan(kandidat=[], errors=["HTTP 302 pada halaman ke-1."]))

    data = client.post("/api/v1/scans/?wait=true", json={"source_id": src.id, "crawl_depth": 1}).json()
    pesan = data["error_message"]
    assert data["status"] == "siap_dipilih"
    assert PESAN_NOL in pesan
    assert f"Catatan: {CATATAN_URL_REGULASI_OJK}" in pesan
    assert "alamat tersimpan: https://ojk.go.id/id/regulasi/*" in pesan and f"dipindai: {DEFAULT_ASPX}" in pesan
    assert "Keterangan pemindai: HTTP 302 pada halaman ke-1." in pesan
    assert data["errors"] == ["HTTP 302 pada halaman ke-1."]
    assert data["stats"]["catatan_url"] == CATATAN_URL_REGULASI_OJK


def test_u10_nol_kandidat_terblokir(db_session: Session, monkeypatch):
    sess = _jalankan_langsung(db_session, monkeypatch, "https://contoh-rekaan.go.id/",
                              _CrawlerTiruan(kandidat=[], errors=["terblokir_captcha: x"], blocked=True))
    assert sess.status == StatusPindai.siap_dipilih
    assert "memblokir akses otomatis" in sess.error_message
    assert sess.blocked is True


def test_u11_ada_kandidat_tanpa_pesan(db_session: Session, monkeypatch):
    sess = _jalankan_langsung(db_session, monkeypatch, DEFAULT_ASPX, _CrawlerTiruan(kandidat=_kandidat(2)))
    assert sess.status == StatusPindai.siap_dipilih
    assert sess.error_message is None
    src = db_session.query(ScrapingSource).filter(ScrapingSource.id == sess.source_id).one()
    assert src.last_run_message.startswith("Dipindai: 1 halaman, 2 PDF")
    assert PESAN_NOL not in src.last_run_message


# ---------------------------------------------------------------------------
# C.3 Kegagalan crawler (mis. JDIH) -> pesan yang bisa dipahami
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("galat, potongan", [
    (httpx.ConnectError("[Errno 11001] getaddrinfo failed rekaan"), "tidak dapat terhubung ke jdih.ojk.go.id"),
    (httpx.ReadTimeout("timed out rekaan"), "jdih.ojk.go.id tidak merespons dalam batas waktu"),
    (BlockedUrlError("Gagal melakukan resolusi DNS untuk host 'jdih.ojk.go.id'."), "alamat sumber tidak dapat diakses"),
    (KeyError("aaData_rekaan"), "kesalahan tak terduga"),
], ids=["koneksi", "timeout", "diblokir", "tak_terduga"])
def test_u12_crawler_jdih_gagal_pesan_terbaca(db_session: Session, monkeypatch, galat, potongan):
    sess = _jalankan_langsung(db_session, monkeypatch, "https://jdih.ojk.go.id", _CrawlerTiruan(galat=galat))
    assert sess.status == StatusPindai.gagal
    assert sess.error_message.startswith("Pemindaian gagal")
    assert potongan in sess.error_message
    for mentah in ("Traceback", "ConnectError", "ReadTimeout", "KeyError", "aaData_rekaan", "Errno"):
        assert mentah not in sess.error_message
    src = db_session.query(ScrapingSource).filter(ScrapingSource.id == sess.source_id).one()
    assert src.last_run_status == "gagal"
    assert src.last_run_message == sess.error_message


# ---------------------------------------------------------------------------
# C.2 JDIH: API menjawab non-200 berulang -> alasan tercatat
# ---------------------------------------------------------------------------

def _jdih_dengan_jawaban(monkeypatch, status_code: int, body: str):
    panggilan = []

    def handler(request: httpx.Request) -> httpx.Response:
        panggilan.append(str(request.url))
        return httpx.Response(status_code, text=body)

    klien_asli = httpx.Client
    monkeypatch.setattr("app.crawlers.jdih_api.httpx.Client",
                        lambda **kw: klien_asli(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr("app.crawlers.jdih_api.time.sleep", lambda s: None)
    crawler = JdihApiCrawler(delay_seconds=0, allow_private=True, head_for_size=False)
    return crawler.scan("https://jdih.ojk.go.id", 1, max_pages=1), panggilan


def test_u13_jdih_http_non_200_tercatat(monkeypatch):
    res, panggilan = _jdih_dengan_jawaban(monkeypatch, 500, "galat server rekaan")
    assert len(panggilan) == 3
    assert "/Web/ViewPeraturanHome/ListDataPeraturan" in panggilan[0]
    assert res.candidates == [] and res.blocked is False
    assert res.errors == ["HTTP 500 saat mengakses JDIH API pada offset 0 (3 kali percobaan)."]


def test_u14_jdih_waf_ditandai_terblokir(monkeypatch):
    res, _ = _jdih_dengan_jawaban(monkeypatch, 403, "<html>Request Rejected. Your support ID is: 123 rekaan</html>")
    assert res.blocked is True
    assert res.errors and res.errors[0].startswith("terblokir_captcha:")
