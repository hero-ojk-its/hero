"""
tests/test_uat_1_10_a1a_sumber_bintang.py
UAT Fase 1 No 1.10 opsi A-1a (keputusan QA): alamat situs web yang path-nya berakhiran `/*` disimpan APA ADANYA
sebagai sumber sendiri, sehingga `https://www.ojk.go.id/id/regulasi/*` boleh berdampingan dengan sumber
default.aspx. Pengecualian HANYA untuk akhiran `/*`; bentuk lain tetap dinormalisasi seperti sebelumnya.
Pemindaian tetap memakai URL hasil normalisasi (URL di DB tidak diubah).

TANPA jaringan: DNS ditiru, crawler ditiru. Data rekaan.
"""
import re
import socket

import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers.base import PdfCandidate, ScanResult
from app.crawlers.url_utils import CATATAN_URL_BINTANG, CATATAN_URL_REGULASI_OJK
from app.models.scraping_source import ScrapingSource

DEFAULT_ASPX = "https://ojk.go.id/id/regulasi/default.aspx"
OJK_BINTANG = "https://www.ojk.go.id/id/regulasi/*"
URL_API = "/api/v1/scraping-sources/"


@pytest.fixture
def dns_tiruan(monkeypatch):
    def _getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr("app.crawlers.url_utils.socket.getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(settings, "crawl_allow_private_networks", False)


def _post(client, nama: str, url: str):
    return client.post(URL_API, json={"name": nama, "url": url, "source_type": "situs_web", "crawl_depth": 1})


def _buat(client, nama: str, url: str) -> dict:
    resp = _post(client, nama, url)
    assert resp.status_code == 201, resp.text
    return resp.json()


class _CrawlerTiruan:
    name = "tiruan"

    def __init__(self):
        self.url_get_crawler = None
        self.url_scan = None

    def scan(self, url, depth, *, max_pages=200, max_candidates=5000, progress=None, should_cancel=None):
        self.url_scan = url
        kandidat = [PdfCandidate(url="https://ojk.go.id/id/regulasi/Documents/rekaan-a1a.pdf",
                                 filename="rekaan-a1a.pdf")]
        return ScanResult(candidates=kandidat, pages_visited=1, errors=[], blocked=False,
                          stats={"pages_visited": 1})


def _pasang_crawler(monkeypatch) -> _CrawlerTiruan:
    crawler = _CrawlerTiruan()

    def _get_crawler(settings_, source_url=None, crawler_adapter=None):
        crawler.url_get_crawler = source_url
        return crawler
    monkeypatch.setattr("app.services.scan_service.get_crawler", _get_crawler)
    return crawler


def test_a01_bintang_ojk_tersimpan_berdampingan_dengan_default_aspx(client, db_session: Session, dns_tiruan):
    ada = _buat(client, "OJK Rekaan A01", DEFAULT_ASPX)
    baru = _buat(client, "Uji DPEA A01", OJK_BINTANG)
    assert baru["url"] == OJK_BINTANG
    assert baru["id"] != ada["id"]
    urls = {s.url for s in db_session.query(ScrapingSource).all()}
    assert {DEFAULT_ASPX, OJK_BINTANG} <= urls


def test_a02_bintang_sama_persis_dua_kali_pesan_opsi_b(client, db_session: Session, dns_tiruan):
    pertama = _buat(client, "Uji DPEA A02", OJK_BINTANG)
    jumlah = db_session.query(ScrapingSource).count()
    resp = _post(client, "Uji DPEA A02 Kembar", OJK_BINTANG)
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert isinstance(detail, str)
    assert "sudah terdaftar" in detail
    assert f"ID {pertama['id']}" in detail
    m = re.search(r"\bID\s+(\d+)\b", detail, re.IGNORECASE)
    assert m and int(m.group(1)) == pertama["id"]
    assert OJK_BINTANG in detail
    assert db_session.query(ScrapingSource).count() == jumlah


@pytest.mark.parametrize("url, harap", [
    ("https://contoh-rekaan-a03.go.id/x/*", "https://contoh-rekaan-a03.go.id/x/*"),   # akhiran /* -> apa adanya
    ("https://contoh-rekaan-a03.go.id/x*", "https://contoh-rekaan-a03.go.id/x"),      # tanpa garis miring -> dibuang
    ("https://contoh-rekaan-a03.go.id/y/**", "https://contoh-rekaan-a03.go.id/y/"),   # bukan akhiran /* -> dibuang
    ("  https://contoh-rekaan-a03.go.id/z/*  ", "https://contoh-rekaan-a03.go.id/z/*"),  # di-strip saja
], ids=["garis_bintang", "bintang_saja", "dua_bintang", "spasi"])
def test_a03_hanya_akhiran_garis_bintang_yang_dikecualikan(client, db_session: Session, dns_tiruan, url, harap):
    assert _buat(client, f"Rekaan A03 {harap}", url)["url"] == harap


@pytest.mark.parametrize("url", [
    "https://www.ojk.go.id/id/regulasi/",
    "https://ojk.go.id/id/regulasi",
])
def test_a04_regulasi_ojk_tanpa_bintang_tetap_ke_default_aspx(client, db_session: Session, dns_tiruan, url):
    assert _buat(client, "OJK Rekaan A04", url)["url"] == DEFAULT_ASPX


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/dokumen/*",
    "http://169.254.169.254/latest/*",
    "http://10.0.0.5/regulasi/*",
])
def test_a05_bintang_ke_alamat_privat_tetap_ditolak_ssrf(client, db_session: Session, dns_tiruan, url):
    jumlah = db_session.query(ScrapingSource).count()
    resp = _post(client, "Rekaan A05", url)
    assert resp.status_code == 400
    assert "SSRF" in resp.json()["detail"]
    assert db_session.query(ScrapingSource).count() == jumlah


def test_a05b_bintang_ke_host_yang_resolve_ke_ip_privat_ditolak(client, db_session: Session, monkeypatch):
    def _getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 0))]
    monkeypatch.setattr("app.crawlers.url_utils.socket.getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(settings, "crawl_allow_private_networks", False)
    resp = _post(client, "Rekaan A05b", "https://internal-rekaan.go.id/x/*")
    assert resp.status_code == 400
    assert "SSRF" in resp.json()["detail"]


@pytest.mark.parametrize("metode", ["put", "patch"])
def test_a06_ubah_sumber_ke_bintang_tersimpan_apa_adanya(client, db_session: Session, dns_tiruan, metode):
    _buat(client, "OJK Rekaan A06 Default", DEFAULT_ASPX)
    src = _buat(client, f"Rekaan A06 {metode}", "https://contoh-rekaan-a06.go.id/awal/")
    kirim = getattr(client, metode)
    resp = kirim(f"{URL_API}{src['id']}", json={"url": OJK_BINTANG})
    assert resp.status_code == 200, resp.text
    assert resp.json()["url"] == OJK_BINTANG

    # Bentuk tanpa garis-bintang tetap dinormalisasi (dan kembar dengan default.aspx yang sudah ada)
    resp = kirim(f"{URL_API}{src['id']}", json={"url": "https://ojk.go.id/id/regulasi/"})
    assert resp.status_code == 400
    assert DEFAULT_ASPX in resp.json()["detail"]

    # SSRF tetap berlaku saat mengubah
    resp = kirim(f"{URL_API}{src['id']}", json={"url": "http://127.0.0.1/x/*"})
    assert resp.status_code == 400 and "SSRF" in resp.json()["detail"]


def test_a07_scan_sumber_bintang_memakai_url_ternormalisasi(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _buat(client, "Uji DPEA A07", OJK_BINTANG)
    crawler = _pasang_crawler(monkeypatch)

    resp = client.post("/api/v1/scans/?wait=true", json={"source_id": src["id"], "crawl_depth": 1})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "siap_dipilih"
    assert data["start_url"] == DEFAULT_ASPX
    assert crawler.url_get_crawler == DEFAULT_ASPX
    assert crawler.url_scan == DEFAULT_ASPX
    assert data["stats"]["catatan_url"] == CATATAN_URL_REGULASI_OJK

    db_session.expire_all()
    assert db_session.query(ScrapingSource).filter(ScrapingSource.id == src["id"]).one().url == OJK_BINTANG


def test_a08_scan_sumber_bintang_situs_lain(client, db_session: Session, dns_tiruan, monkeypatch):
    src = _buat(client, "Rekaan A08", "https://contoh-rekaan-a08.go.id/dokumen/*")
    crawler = _pasang_crawler(monkeypatch)
    data = client.post("/api/v1/scans/?wait=true", json={"source_id": src["id"], "crawl_depth": 1}).json()
    assert data["start_url"] == "https://contoh-rekaan-a08.go.id/dokumen/"
    assert crawler.url_scan == "https://contoh-rekaan-a08.go.id/dokumen/"
    assert data["stats"]["catatan_url"] == CATATAN_URL_BINTANG


def test_a09_hapus_sumber_bintang_tidak_menyentuh_sumber_lain(client, db_session: Session, dns_tiruan):
    lain = _buat(client, "OJK Rekaan A09", DEFAULT_ASPX)
    bintang = _buat(client, "Uji DPEA A09", OJK_BINTANG)
    resp = client.delete(f"{URL_API}{bintang['id']}")
    assert resp.status_code in (200, 204), resp.text
    db_session.expire_all()
    assert db_session.query(ScrapingSource).filter(ScrapingSource.id == bintang["id"]).first() is None
    tetap = db_session.query(ScrapingSource).filter(ScrapingSource.id == lain["id"]).one()
    assert tetap.url == DEFAULT_ASPX
