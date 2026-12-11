"""Crawler SharePoint OJK: alamat halaman detail satu peraturan (UAT 1.3 / Bebas 1).

Dulu ``…/regulasi/Pages/<peraturan>.aspx`` dibaca sebagai halaman daftar; tautan
lampirannya (folder ``Documents/Pages/…``) cocok dengan pola tautan artikel, lalu
PDF-nya dibuka sebagai halaman HTML → 0 PDF.
"""
import httpx
import pytest

from app.crawlers import sharepoint_postback as sp

_REAL_CLIENT = httpx.Client
DETAIL = ("https://www.ojk.go.id/id/regulasi/Pages/"
          "PADK-11-Tahun-2026-Pelaksanaan-Penawaran-Umum-Efek.aspx")
LAMPIRAN = "/id/regulasi/Documents/Pages/PADK-11-Tahun-2026/"


def _detail_html() -> str:
    return ("<html><title>PADK 11 Tahun 2026 - Otoritas Jasa Keuangan</title><body>"
            "Nomor Regulasi : 11/PADK.04/2026"
            f'<a href="{LAMPIRAN}PADK%2011%20Tahun%202026.pdf">Batang Tubuh</a>'
            f'<a href="{LAMPIRAN}Abstrak%20PADK%2011%20Tahun%202026.pdf">Abstrak</a>'
            f'<a href="{LAMPIRAN}FAQ%20PADK%2011%20Tahun%202026.pdf">FAQ</a>'
            "</body></html>")


def _install(monkeypatch, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.path.lower().endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-1.7", headers={"content-type": "application/pdf"})
        return httpx.Response(200, text=_detail_html())

    def factory(*a, **kw):
        kw.pop("verify", None)
        return _REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(sp.httpx, "Client", factory)
    monkeypatch.setattr(sp, "guard_url", lambda *a, **k: None)


@pytest.mark.parametrize("url,expected", [
    (DETAIL, True),
    ("https://www.ojk.go.id/id/regulasi/otoritas-jasa-keuangan/peraturan-ojk/Pages/POJK-1.aspx", True),
    ("https://ojk.go.id/id/regulasi/default.aspx", False),
    ("https://www.ojk.go.id/id/regulasi/Pages/Default.aspx", False),
    ("https://www.ojk.go.id/id/regulasi/otoritas-jasa-keuangan/rancangan-regulasi/Default.aspx", False),
    (f"https://www.ojk.go.id{LAMPIRAN}PADK.pdf", False),
])
def test_is_detail_url(url, expected):
    assert sp.is_detail_url(url) is expected


def test_halaman_detail_menghasilkan_lampirannya(monkeypatch):
    seen = []
    _install(monkeypatch, seen)
    c = sp.SharepointPostbackCrawler(delay_seconds=0, head_for_size=False)
    res = c.scan(DETAIL, 1, max_pages=5)

    assert res.stats["pdfs_found"] == 3
    assert res.stats["regulations_found"] == 1
    assert {cand.doc_kind for cand in res.candidates} == {"utama", "abstrak", "faq"}
    # Tidak ada postback halaman daftar, dan PDF tidak pernah diminta sebagai halaman HTML.
    assert all(m == "GET" for m, _ in seen)
    assert sum(1 for _, p in seen if p.endswith(".aspx")) == 1


def test_tautan_berkas_bukan_tautan_artikel(monkeypatch):
    """Halaman daftar yang memuat tautan PDF di folder Documents/Pages tidak membukanya sebagai detail."""
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path.endswith("default.aspx"):
            return httpx.Response(200, text=(
                f'<a href="{LAMPIRAN}x.pdf">x</a>'
                '<a href="/id/regulasi/Pages/reg-a.aspx">a</a>'))
        return httpx.Response(200, text=_detail_html())

    def factory(*a, **kw):
        kw.pop("verify", None)
        return _REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(sp.httpx, "Client", factory)
    monkeypatch.setattr(sp, "guard_url", lambda *a, **k: None)
    c = sp.SharepointPostbackCrawler(delay_seconds=0, head_for_size=False)
    res = c.scan("https://www.ojk.go.id/id/regulasi/default.aspx", 1, max_pages=1)

    assert res.stats["regulations_found"] == 1
    assert not any(p.endswith("x.pdf") for p in seen)
