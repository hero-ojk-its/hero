"""Alamat halaman detail satu peraturan di ojk.go.id (UAT 1.3 / Bebas 1).

``…/regulasi/Pages/<peraturan>.aspx`` dulu dibaca sebagai halaman daftar dan
menghasilkan 0 rekaman; worker push juga mengirim seluruh register sumber,
bukan satu peraturan yang diminta.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from hero import inventory as inv
from hero.config import SiteSource
from hero.ingest import sharepoint as sp
from hero.kb.catalog import Catalog

FIX = Path(__file__).parent / "fixtures" / "html"
DETAIL = "https://ojk.go.id/id/regulasi/Pages/PADK-45-PADK06-2025-Laporan-Bulanan.aspx"


@pytest.mark.parametrize("url,expected", [
    (DETAIL, True),
    ("https://www.ojk.go.id/id/regulasi/otoritas-jasa-keuangan/peraturan-ojk/Pages/POJK-1.aspx", True),
    ("https://ojk.go.id/id/regulasi/default.aspx", False),
    ("https://www.ojk.go.id/id/regulasi/Pages/Default.aspx", False),
    ("https://www.ojk.go.id/id/regulasi/otoritas-jasa-keuangan/rancangan-regulasi/Default.aspx", False),
    ("https://ojk.go.id/id/regulasi/Documents/Pages/PADK-45/PADK%2045.pdf", False),
    ("https://example.go.id/id/regulasi/Pages/x.aspx", False),
])
def test_is_detail_url(url, expected):
    assert sp.is_detail_url(url) is expected


class _Scraper:
    def __init__(self, html: str):
        self.html, self.urls = html, []

    def get_html(self, url, cache=None):
        self.urls.append(url)
        return self.html, False


def test_detail_url_mendaftarkan_satu_rekaman_dengan_lampirannya(tmp_settings, monkeypatch):
    fake = _Scraper((FIX / "ojk_regulasi_detail.html").read_text(encoding="utf-8", errors="replace"))
    monkeypatch.setattr(inv, "WebScraper", lambda *a, **k: _Ctx(fake))
    site = SiteSource(name="OJK", url=DETAIL)

    rep = inv.discover_site(site, tmp_settings)

    assert rep.errors == [] and rep.listed == 1 and rep.enriched == 1
    assert fake.urls == [DETAIL]                      # tidak ada halaman daftar / postback
    with Catalog(tmp_settings.catalog_db) as cat:
        row = cat.get_inventory(DETAIL)
        assert row is not None
        assert row["number"] == "45/PADK.06/2025"
        assert row["document_url"] and row["document_url"].lower().endswith(".pdf")
        assert len(cat.list_inventory(rep.source)) == 1


class _Ctx:
    def __init__(self, s):
        self.s = s

    def __enter__(self):
        return self.s

    def __exit__(self, *exc):
        return False
