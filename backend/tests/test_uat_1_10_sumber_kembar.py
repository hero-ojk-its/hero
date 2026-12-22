"""
tests/test_uat_1_10_sumber_kembar.py
UAT Fase 1 No 1.10 (opsi B): menambah sumber https://ojk.go.id/id/regulasi/* ditolak karena alamatnya kembar
dengan sumber OJK yang sudah ada. Aturan kembar TIDAK berubah; yang berubah hanya pesan penolakannya, yang kini
mengarahkan pengguna ke sumber yang sudah ada (ID + nama + tab tempat menjalankan/mengubahnya).
Sejak opsi A-1a, alamat berakhiran `/*` disimpan apa adanya (tes di test_uat_1_10_a1a_sumber_bintang.py); pesan opsi B
tetap berlaku untuk alamat lain yang kembar, termasuk `/*` yang sama persis.

Kontrak yang dijaga: HTTP 400, `detail` tetap berupa string, memuat "sudah terdaftar" (dibaca SourceFormModal dan
RealSyncTab.isAlreadyRegisteredUrlError) dan "ID <angka>" pertama = ID sumber yang ada
(RealSyncTab.parseExistingSourceIdFromError). TANPA jaringan: DNS ditiru. Data rekaan.
"""
import re
import socket

import pytest
from sqlalchemy.orm import Session

from app.config import settings
from app.models.scraping_source import ScrapingSource

DEFAULT_ASPX = "https://ojk.go.id/id/regulasi/default.aspx"


@pytest.fixture
def dns_tiruan(monkeypatch):
    def _getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    monkeypatch.setattr("app.crawlers.url_utils.socket.getaddrinfo", _getaddrinfo)
    monkeypatch.setattr(settings, "crawl_allow_private_networks", False)


def _buat_sumber(client, nama: str, url: str) -> dict:
    resp = client.post("/api/v1/scraping-sources/", json={
        "name": nama, "url": url, "source_type": "situs_web", "crawl_depth": 1,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def _id_pertama(pesan: str):
    """Tiruan RealSyncTab.parseExistingSourceIdFromError: ambil 'ID <angka>' pertama."""
    m = re.search(r"\bID\s+(\d+)\b", pesan, re.IGNORECASE)
    return int(m.group(1)) if m else None


def test_k01_url_kembar_pesan_mengarah_ke_sumber_yang_ada(client, db_session: Session, dns_tiruan):
    ada = _buat_sumber(client, "OJK Rekaan K01", "https://ojk.go.id/id/regulasi/")
    assert ada["url"] == DEFAULT_ASPX
    jumlah_sebelum = db_session.query(ScrapingSource).count()

    # Alamat tanpa bintang tetap dinormalisasi ke default.aspx sehingga kembar. (Alamat berakhiran /* sejak
    # UAT 1.10 opsi A-1a disimpan apa adanya sebagai sumber sendiri: lihat test_uat_1_10_a1a_sumber_bintang.py.)
    resp = client.post("/api/v1/scraping-sources/", json={
        "name": "Uji DPEA", "url": "https://ojk.go.id/id/regulasi",
        "source_type": "situs_web", "crawl_depth": 1,
    })

    assert resp.status_code == 400  # status HTTP tidak berubah
    detail = resp.json()["detail"]
    assert isinstance(detail, str)  # bentuk detail tidak berubah (tanpa code / field baru)
    assert "sudah terdaftar" in detail
    assert f"ID {ada['id']}" in detail
    assert "'OJK Rekaan K01'" in detail
    assert "tab Scraping URL" in detail
    assert "tidak perlu menambah sumber baru" in detail
    assert DEFAULT_ASPX in detail
    assert _id_pertama(detail) == ada["id"]
    # Aturan kembar tetap: tidak ada sumber baru tersimpan
    assert db_session.query(ScrapingSource).count() == jumlah_sebelum
    assert db_session.query(ScrapingSource).filter(ScrapingSource.name == "Uji DPEA").count() == 0


def test_k02_nama_sumber_memuat_id_tidak_mengecoh_pembaca_fe(client, db_session: Session, dns_tiruan):
    ada = _buat_sumber(client, "Situs ID 999999 Rekaan", "https://contoh-rekaan-k02.go.id/peraturan/")
    resp = client.post("/api/v1/scraping-sources/", json={
        "name": "Sumber Kembar K02", "url": "https://contoh-rekaan-k02.go.id/peraturan/",
        "source_type": "situs_web", "crawl_depth": 1,
    })
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "'Situs ID 999999 Rekaan'" in detail
    assert _id_pertama(detail) == ada["id"]


def test_k03_alamat_berbeda_tetap_diterima(client, db_session: Session, dns_tiruan):
    _buat_sumber(client, "Sumber K03 A", "https://contoh-rekaan-k03.go.id/a/")
    _buat_sumber(client, "Sumber K03 B", "https://contoh-rekaan-k03.go.id/b/")
