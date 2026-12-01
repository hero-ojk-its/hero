"""
tests/test_guard_redirect_onedrive.py
SSRF: setiap permintaan keluar crawler OneDrive (tautan berbagi, tiap lompatan redirect, panggilan `_api` ke site_base,
unduhan dan redirect-nya) diperiksa guard_url SEBELUM dikirim (hook `request` httpx, url_utils.pasang_guard_url).
Juga crawler JDIH dan SharePoint OJK (unduhan follow_redirects=True).

TANPA jaringan: httpx.MockTransport mencatat setiap permintaan yang BENAR-BENAR dikirim; DNS ditiru lewat
`app.crawlers.url_utils.socket.getaddrinfo` (pola tests/test_scraping_url_ojk.py). allow_private=False. Data rekaan.
"""
import hashlib
import socket
import uuid
from typing import Callable, Dict, List
from urllib.parse import unquote

import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers import jdih_api, onedrive_share, sharepoint_postback
from app.crawlers.base import BlockedUrlError
from app.crawlers.jdih_api import JdihApiCrawler
from app.crawlers.onedrive_share import OneDriveShareCrawler
from app.crawlers.sharepoint_postback import SharepointPostbackCrawler
from app.models.enums import JenisSumber, StatusKandidat, StatusPindai
from app.models.scan_candidate import ScanCandidate
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource

HOST_SAH = "tenant-rekaan.sharepoint.com"
SHARE_URL = f"https://{HOST_SAH}/:f:/g/personal/analis_rekaan/AbCdEf"
SITE = f"https://{HOST_SAH}/personal/analis_rekaan"
ROOT_REL = "/personal/analis_rekaan/Documents/Regulasi Rekaan"
ONEDRIVE_ASPX = f"{SITE}/_layouts/15/onedrive.aspx?id={ROOT_REL.replace(' ', '%20')}"
IP_PUBLIK = "93.184.216.34"


@pytest.fixture
def dns(monkeypatch) -> Dict[str, Callable[[int], str]]:
    """Peta host -> fungsi(n_panggilan) -> IP. Host tak terdaftar -> IP publik rekaan. Tanpa DNS sungguhan."""
    peta: Dict[str, Callable[[int], str]] = {}
    hitung: Dict[str, int] = {}

    def _getaddrinfo(host, port, *a, **k):
        hitung[host] = hitung.get(host, 0) + 1
        ip = peta.get(host, lambda n: IP_PUBLIK)(hitung[host])
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]

    monkeypatch.setattr("app.crawlers.url_utils.socket.getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(settings, "crawl_allow_private_networks", False)
    # Status kelas OneDrive (cookie & tautan asal) dari tes lain tidak boleh terbawa.
    monkeypatch.setattr(OneDriveShareCrawler, "_shared_cookies", {})
    monkeypatch.setattr(OneDriveShareCrawler, "_shared_origin_url", None)
    return peta


def _transport(monkeypatch, modul, routes: Dict[str, httpx.Response]) -> List[str]:
    """Pasang MockTransport pada httpx.Client milik `modul`; kembalikan daftar URL yang benar-benar dikirim."""
    terkirim: List[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = unquote(str(request.url))
        terkirim.append(url)
        for awalan, resp in routes.items():
            if url.startswith(awalan) or awalan in url:
                return resp if not callable(resp) else resp(request)
        return httpx.Response(200, json={"d": {"results": []}})

    klien_asli = httpx.Client

    def factory(*a, **kw):
        kw.pop("verify", None)
        return klien_asli(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(modul.httpx, "Client", factory)
    return terkirim


def _redirect(lokasi: str) -> httpx.Response:
    return httpx.Response(302, headers={"Location": lokasi})


def _tidak_ada(terkirim: List[str], potongan: str) -> None:
    assert not any(potongan in u for u in terkirim), terkirim


# ---------------------------------------------------------------------------
# OneDrive: inisialisasi sesi tautan berbagi
# ---------------------------------------------------------------------------

def test_g01_tautan_dialihkan_ke_localhost_diblokir(monkeypatch, dns):
    terkirim = _transport(monkeypatch, onedrive_share, {SHARE_URL: _redirect("http://127.0.0.1:8080/admin/rahasia")})
    res = OneDriveShareCrawler(delay_seconds=0, allow_private=False).scan(SHARE_URL, depth=1)

    _tidak_ada(terkirim, "127.0.0.1")
    assert terkirim == [SHARE_URL]
    assert res.candidates == []
    assert len(res.errors) == 1
    galat = res.errors[0]
    assert galat.startswith("Tautan OneDrive dialihkan ke alamat yang tidak diizinkan (")
    assert "127.0.0.1" in galat and galat.endswith(").")
    assert "Traceback" not in galat and "BlockedUrlError" not in galat


def test_g02_redirect_bertingkat_lompatan_kedua_ke_metadata_cloud(monkeypatch, dns):
    hop1 = f"https://{HOST_SAH}/redirect-rekaan/1"
    terkirim = _transport(monkeypatch, onedrive_share, {
        SHARE_URL: _redirect(hop1),
        hop1: _redirect("http://169.254.169.254/latest/meta-data/iam/"),
    })
    res = OneDriveShareCrawler(delay_seconds=0, allow_private=False).scan(SHARE_URL, depth=1)

    assert terkirim == [SHARE_URL, hop1]  # lompatan pertama (sah) terkirim
    _tidak_ada(terkirim, "169.254.169.254")
    assert "169.254.169.254" in res.errors[0]
    assert res.errors[0].startswith("Tautan OneDrive dialihkan ke alamat yang tidak diizinkan")


def test_g03_site_base_berubah_ke_alamat_privat_api_tidak_dikirim(monkeypatch, dns):
    # Tautan berbagi di host lain; site_base (host akhir) sah saat redirect, lalu berubah arah ke jaringan privat
    # (DNS rebinding) saat panggilan _api -> _api tidak boleh dikirim.
    share_lain = "https://1drv.ms/f/s!rekaan"
    dns[HOST_SAH] = lambda n: IP_PUBLIK if n == 1 else "10.20.30.40"
    terkirim = _transport(monkeypatch, onedrive_share, {
        share_lain: _redirect(ONEDRIVE_ASPX),
        f"{SITE}/_layouts/15/onedrive.aspx": httpx.Response(200, text="<html>tata letak rekaan</html>"),
    })
    res = OneDriveShareCrawler(delay_seconds=0, allow_private=False).scan(share_lain, depth=1)

    assert terkirim == [share_lain, unquote(ONEDRIVE_ASPX)]
    _tidak_ada(terkirim, "_api")
    assert res.candidates == []
    assert res.errors == [
        f"Pemindaian OneDrive dihentikan: alamat tidak diizinkan (Akses ke host '{HOST_SAH}' yang mengarah ke "
        "IP privat/lokal (10.20.30.40) diblokir demi keamanan (SSRF).)."
    ]


def test_g04_alur_sah_kandidat_tetap_ditemukan(monkeypatch, dns):
    terkirim = _transport(monkeypatch, onedrive_share, {
        SHARE_URL: _redirect(ONEDRIVE_ASPX),
        f"{SITE}/_layouts/15/onedrive.aspx": httpx.Response(200, text="<html>tata letak rekaan</html>"),
        "Regulasi Rekaan')/Files": httpx.Response(200, json={"d": {"results": [
            {"Name": "POJK_7_2026_rekaan.pdf", "ServerRelativeUrl": f"{ROOT_REL}/POJK_7_2026_rekaan.pdf", "Length": "321"},
        ]}}),
    })
    res = OneDriveShareCrawler(delay_seconds=0, allow_private=False).scan(SHARE_URL, depth=1)
    assert res.errors == []
    assert [c.filename for c in res.candidates] == ["POJK_7_2026_rekaan.pdf"]
    assert any("/_api/web/GetFolderByServerRelativeUrl" in u for u in terkirim)


def test_g05_tautan_privat_halaman_masuk_tetap_dikenali(monkeypatch, dns):
    _transport(monkeypatch, onedrive_share, {
        SHARE_URL: _redirect("https://login.microsoftonline.com/common/oauth2/authorize?rekaan=1"),
        "https://login.microsoftonline.com/": httpx.Response(200, text="<html>masuk</html>"),
    })
    res = OneDriveShareCrawler(delay_seconds=0, allow_private=False).scan(SHARE_URL, depth=1)
    assert res.errors == [onedrive_share.PESAN_TAUTAN_TIDAK_PUBLIK]


# ---------------------------------------------------------------------------
# OneDrive: unduhan berkas
# ---------------------------------------------------------------------------

UNDUH = f"{SITE}/_layouts/15/download.aspx?SourceUrl={ROOT_REL}/POJK_7_2026_rekaan.pdf"


def test_g06_unduhan_dialihkan_ke_alamat_privat(monkeypatch, dns):
    terkirim = _transport(monkeypatch, onedrive_share, {
        f"{SITE}/_layouts/15/download.aspx": _redirect("http://192.168.10.5/berkas_rekaan.pdf"),
    })
    with pytest.raises(BlockedUrlError) as exc:
        OneDriveShareCrawler(delay_seconds=0, allow_private=False).fetch(UNDUH)
    assert "192.168.10.5" in str(exc.value)
    _tidak_ada(terkirim, "192.168.10.5")


def test_g07_unduhan_sah_tetap_berhasil(monkeypatch, dns):
    _transport(monkeypatch, onedrive_share, {
        f"{SITE}/_layouts/15/download.aspx": httpx.Response(
            200, content=b"%PDF-1.4 rekaan", headers={"content-disposition": 'attachment; filename="POJK_7_2026_rekaan.pdf"'}),
    })
    berkas = OneDriveShareCrawler(delay_seconds=0, allow_private=False).fetch(UNDUH)
    assert berkas.content == b"%PDF-1.4 rekaan" and berkas.filename == "POJK_7_2026_rekaan.pdf"


def test_g08_tarik_onedrive_redirect_privat_gagal_per_item(client, db_session: Session, monkeypatch, dns):
    """Alur tarik (pull): unduhan yang dialihkan ke alamat privat -> kandidat gagal, tanpa permintaan ke alamat itu."""
    terkirim = _transport(monkeypatch, onedrive_share, {
        f"{SITE}/_layouts/15/download.aspx": _redirect("http://10.9.8.7/berkas_rekaan.pdf"),
    })
    crawler = OneDriveShareCrawler(delay_seconds=0, allow_private=False)
    monkeypatch.setattr("app.services.scan_service.get_crawler", lambda *a, **k: crawler)

    src = ScrapingSource(name=f"OneDrive Rekaan {uuid.uuid4().hex[:6]}", url=SHARE_URL,
                         source_type=JenisSumber.onedrive_public)
    db_session.add(src)
    db_session.flush()
    sess = ScanSession(source_id=src.id, start_url=SHARE_URL, crawl_depth=1, mode="simple_http",
                       status=StatusPindai.siap_dipilih, errors=[], stats={})
    db_session.add(sess)
    db_session.flush()
    cand = ScanCandidate(scan_id=sess.id, url=UNDUH, url_hash=hashlib.sha256(UNDUH.encode()).hexdigest(),
                         filename="POJK_7_2026_rekaan.pdf", match_status=StatusKandidat.baru, selected=True)
    db_session.add(cand)
    db_session.commit()

    resp = client.post(f"/api/v1/scans/{sess.id}/pull?wait=true", json={"destination": "knowledge_base"})
    assert resp.status_code == 200, resp.text
    _tidak_ada(terkirim, "10.9.8.7")

    db_session.expire_all()
    cand = db_session.query(ScanCandidate).filter(ScanCandidate.id == cand.id).one()
    assert cand.pull_outcome == "gagal"
    assert "10.9.8.7" in cand.message
    assert "Traceback" not in cand.message


# ---------------------------------------------------------------------------
# A.5 Crawler lain: JDIH dan SharePoint OJK (unduhan follow_redirects=True)
# ---------------------------------------------------------------------------

def test_g09_jdih_unduhan_redirect_privat_diblokir(monkeypatch, dns):
    url = "https://jdih.ojk.go.id/Content/Peraturan/rekaan.pdf"
    terkirim = _transport(monkeypatch, jdih_api, {url: _redirect("http://127.0.0.1/rekaan.pdf")})
    with pytest.raises(BlockedUrlError):
        JdihApiCrawler(delay_seconds=0, allow_private=False).fetch(url)
    assert terkirim == [url]


def test_g10_sharepoint_ojk_unduhan_redirect_privat_diblokir(monkeypatch, dns):
    url = "https://ojk.go.id/id/regulasi/Documents/rekaan.pdf"
    terkirim = _transport(monkeypatch, sharepoint_postback, {url: _redirect("http://169.254.169.254/rekaan.pdf")})
    with pytest.raises(BlockedUrlError):
        SharepointPostbackCrawler(delay_seconds=0, allow_private=False).fetch(url)
    assert terkirim == [url]


def test_g11_sharepoint_ojk_unduhan_sah_tetap_berhasil(monkeypatch, dns):
    url = "https://ojk.go.id/id/regulasi/Documents/rekaan.pdf"
    tujuan = "https://ojk.go.id/id/regulasi/Documents/rekaan-final.pdf"
    _transport(monkeypatch, sharepoint_postback, {
        url: _redirect(tujuan),
        tujuan: httpx.Response(200, content=b"%PDF-1.7 rekaan"),
    })
    berkas = SharepointPostbackCrawler(delay_seconds=0, allow_private=False).fetch(url)
    assert berkas.content == b"%PDF-1.7 rekaan"


def test_g12_hook_dipanggil_untuk_setiap_lompatan(monkeypatch, dns):
    """Bukti langsung: pemeriksa dipanggil untuk tiap permintaan, termasuk tiap lompatan redirect."""
    from app.crawlers.url_utils import pasang_guard_url

    diperiksa: List[str] = []
    rute = {
        "https://a-rekaan.go.id/1": _redirect("https://b-rekaan.go.id/2"),
        "https://b-rekaan.go.id/2": _redirect("https://c-rekaan.go.id/3"),
        "https://c-rekaan.go.id/3": httpx.Response(200, text="ok"),
    }
    klien = httpx.Client(transport=httpx.MockTransport(lambda r: rute[str(r.url)]))
    pasang_guard_url(klien, False, pemeriksa=lambda u, ap: diperiksa.append(u))
    with klien:
        assert klien.get("https://a-rekaan.go.id/1", follow_redirects=True).text == "ok"
    assert diperiksa == ["https://a-rekaan.go.id/1", "https://b-rekaan.go.id/2", "https://c-rekaan.go.id/3"]
