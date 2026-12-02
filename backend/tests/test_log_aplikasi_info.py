"""
tests/test_log_aplikasi_info.py
Log INFO aplikasi (logger `hero` dan turunannya) tercetak ke stderr dengan level dari LOG_LEVEL, tepat satu kali,
tanpa menyentuh root/uvicorn/sqlalchemy/httpx, dan tanpa isi sensitif. Data rekaan.
"""
import logging
import re

import pytest
from sqlalchemy.orm import Session

import app.main  # noqa: F401  (memanggil konfigurasi_log saat impor)
from app.config import Settings, settings
from app.core import log_aplikasi, memori
from app.core.log_aplikasi import konfigurasi_log
from app.crawlers.base import PdfCandidate, ScanResult
from app.crawlers.url_utils import url_untuk_log
from app.models.enums import JenisSumber, StatusPindai
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource
from app.services.file_validation import FileValidationError, validate_pdf
from app.services.scan_service import ScanService

hero = logging.getLogger("hero")
BENTUK = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} INFO (hero[\w.]*) (.*)$")


@pytest.fixture(autouse=True)
def pulihkan_logger():
    """Kembalikan level & handler `hero` setelah tiap tes; mulai dari konfigurasi bawaan (INFO)."""
    level, handlers = hero.level, list(hero.handlers)
    konfigurasi_log("INFO")
    yield
    hero.handlers[:] = handlers
    hero.setLevel(level)


def _baris(teks: str, cari: str) -> list:
    return [b for b in teks.splitlines() if cari in b]


def test_i01_level_efektif_info_dan_logger_lain_tidak_disentuh():
    assert Settings.model_fields["log_level"].default == "INFO"
    for nama in ("hero", "hero.scan", "hero.memori", "hero.crawler.onedrive_share"):
        assert logging.getLogger(nama).getEffectiveLevel() == logging.INFO, nama

    lain = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy", "sqlalchemy.engine", "httpx")
    awal = {n: (logging.getLogger(n).level, list(logging.getLogger(n).handlers)) for n in lain}
    hero.handlers.clear()
    konfigurasi_log("DEBUG")
    assert {n: (logging.getLogger(n).level, list(logging.getLogger(n).handlers)) for n in lain} == awal
    assert logging.getLogger("httpx").getEffectiveLevel() > logging.INFO


def test_i02_log_level_warning_menahan_info(monkeypatch, capsys):
    monkeypatch.setattr(settings, "log_level", "warning")  # huruf kecil diterima
    monkeypatch.setattr(memori, "baca_rss_mb", lambda: (1.0, 2.0))
    konfigurasi_log()
    logging.getLogger("hero.scan").info("uji info tertahan")
    memori.catat_memori("uji tertahan")
    logging.getLogger("hero.scan").warning("uji peringatan lolos")
    galat = capsys.readouterr().err
    assert "tertahan" not in galat
    assert len(_baris(galat, "uji peringatan lolos")) == 1


def test_i03_konfigurasi_idempoten():
    hero.handlers.clear()
    for _ in range(3):
        konfigurasi_log()
    assert len(hero.handlers) == 1 and isinstance(hero.handlers[0], log_aplikasi.HandlerStderr)

    # handler yang sudah ada dihormati: tidak ditambah
    hero.handlers[:] = [logging.NullHandler()]
    konfigurasi_log()
    assert len(hero.handlers) == 1 and isinstance(hero.handlers[0], logging.NullHandler)


def test_i04_nilai_tidak_sah_memakai_info(capsys):
    konfigurasi_log("ngawur")
    assert hero.level == logging.INFO
    assert len(_baris(capsys.readouterr().err, "LOG_LEVEL tidak sah")) == 1


def test_i05_baris_memori_tepat_satu_kali(monkeypatch, capfd):
    monkeypatch.setattr(memori, "baca_rss_mb", lambda: (321.4, 654.6))
    memori.catat_memori("sesi scan #7")
    baris = _baris(capfd.readouterr().err, "[Memori]")
    assert len(baris) == 1
    cocok = BENTUK.match(baris[0])
    assert cocok and cocok.groups() == ("hero.memori", "[Memori] sesi scan #7 selesai: rss=321 MB puncak=655 MB")
    assert logging.getLogger("hero.memori").handlers == []


def test_i06_info_scan_dari_modul_aplikasi_tercetak(db_session: Session, monkeypatch, capsys):
    class Crawler:
        name = "tiruan"

        def scan(self, *a, **k):
            return ScanResult(candidates=[PdfCandidate(url="https://rekaan.go.id/a.pdf", filename="a.pdf")],
                              pages_visited=1, stats={})

    src = ScrapingSource(name="Sumber Rekaan Log", url="https://rekaan.go.id/", source_type=JenisSumber.situs_web)
    db_session.add(src)
    db_session.flush()
    sess = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode="simple_http", status=StatusPindai.antrian)
    db_session.add(sess)
    db_session.commit()
    sid = sess.id
    monkeypatch.setattr("app.services.scan_service.get_crawler", lambda *a, **k: Crawler())
    capsys.readouterr()
    ScanService(db_session).execute_scan(sid)

    baris = _baris(capsys.readouterr().err, f"[Scan] Sesi #{sid} selesai dipindai: 1 kandidat ditemukan.")
    assert len(baris) == 1
    assert BENTUK.match(baris[0]).group(1) == "hero.scan"


def test_i07_isi_berkas_rusak_tidak_masuk_log(capsys):
    isi = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages RAHASIA_rekaan >>\nendobj\ntrailer << /Root 1 0 R >>\nstartxref\n9\n%%EOF"
    with pytest.raises(FileValidationError):
        validate_pdf("a.pdf", isi, 10**6)
    baris = _baris(capsys.readouterr().err, " hero ")
    assert len(_baris("\n".join(baris), "PDF rusak atau tidak bisa dibuka")) == 1
    assert not any("RAHASIA" in b for b in baris)


def test_i09_onedrive_nol_kandidat_log_hanya_host(db_session: Session, monkeypatch, capsys):
    """Tautan berbagi OneDrive (path = kunci akses) dan path akun tidak masuk log; `errors` sesi tetap lengkap."""
    tautan = "https://tenant-rekaan.sharepoint.com/:f:/g/personal/akun_rekaan/KunciRekaan123?e=TokenRekaan"
    galat = [
        "HTTP 403 saat membaca berkas di /personal/akun_rekaan/Documents/Folder Rekaan.",
        "Gagal membaca berkas di folder '/:f:/g/personal/akun_rekaan/KunciRekaan123': galat rekaan",
        f"HTTP 404 saat membuka {tautan} rekaan",
    ]

    class Crawler:
        name = "onedrive_share"

        def scan(self, *a, **k):
            return ScanResult(candidates=[], pages_visited=1, errors=galat, stats={})

    src = ScrapingSource(name="OneDrive Rekaan Log", url=tautan, source_type=JenisSumber.onedrive_public)
    db_session.add(src)
    db_session.flush()
    sess = ScanSession(source_id=src.id, start_url=tautan, crawl_depth=1, mode="simple_http", status=StatusPindai.antrian)
    db_session.add(sess)
    db_session.commit()
    sid = sess.id
    monkeypatch.setattr("app.services.scan_service.get_crawler", lambda *a, **k: Crawler())
    capsys.readouterr()
    ScanService(db_session).execute_scan(sid)

    log = capsys.readouterr().err
    baris = _baris(log, f"[Scan] Sesi #{sid}: 0 kandidat dari https://tenant-rekaan.sharepoint.com/…;")
    assert len(baris) == 1 and "HTTP 403 saat membaca berkas di /…" in baris[0]
    for rahasia in ("akun_rekaan", "KunciRekaan123", "TokenRekaan", ":f:", "Folder Rekaan"):
        assert rahasia not in log, rahasia

    db_session.expire_all()
    assert db_session.get(ScanSession, sid).errors == galat


@pytest.mark.parametrize("url, harap", [
    ("https://pengguna:sandi-rekaan@contoh.go.id:8443/dok/?token=rekaan#x", "https://contoh.go.id:8443/dok/"),
    ("https://tenant.sharepoint.com/:f:/g/personal/nama_rekaan/KunciRekaan?e=abc", "https://tenant.sharepoint.com/…"),
    ("https://1drv.ms/f/s!KunciRekaan", "https://1drv.ms/…"),
    ("https://ojk.go.id/id/regulasi/default.aspx", "https://ojk.go.id/id/regulasi/default.aspx"),
    ("http://[rusak", "(URL tidak valid)"),
])
def test_i08_url_untuk_log_tanpa_rahasia(url, harap):
    assert url_untuk_log(url) == harap
