"""
tests/test_memori_backend.py
Hemat memori backend (OOM staging 1 Des 2026): isi berkas besar dilepas segera, job analisa tidak menumpuk, kueri
banyak dokumen tidak memuat teks utuh, dan catatan `[Memori]` di log. Tanpa jaringan; berkas sintetis. Data rekaan.
"""
import asyncio
import hashlib
import io
import logging
import sys
import tempfile
import time
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.config import settings
from app.core import memori
from app.crawlers import jdih_api, onedrive_share, sharepoint_postback
from app.crawlers.base import FetchTooLargeError
from app.models.analysis_run import AnalysisRun
from app.models.document import Document, tanpa_teks_besar
from app.models.enums import (
    JenisAnalisa,
    KlasifikasiAkses,
    ModeAnalisa,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
)
from app.models.job_ingest import JobIngest
from app.routers.ml_gateway import _AnalisaJobStore
from app.services import file_validation, metadata_extraction_service
from app.services.analysis_run_service import get_analysis_runs_list, record_run
from app.services.file_validation import FileValidationError, sha256_berkas, validate_pdf
from tests.conftest import make_pdf

FORM = {"document_role": "corpus_eksisting", "access_classification": "publik"}


# ---------------------------------------------------------------------------
# Catatan [Memori]
# ---------------------------------------------------------------------------

def test_m01_baca_rss_tidak_galat_di_semua_platform():
    angka = memori.baca_rss_mb()
    if sys.platform.startswith("linux"):
        rss, puncak = angka
        assert 5 < rss <= puncak
    else:
        assert angka is None
    memori.catat_memori("uji platform")  # tidak melempar galat


def test_m02_baris_log_memori(monkeypatch, caplog):
    monkeypatch.setattr(memori, "baca_rss_mb", lambda: (321.4, 654.6))
    with caplog.at_level(logging.INFO, logger="hero.memori"):
        memori.catat_memori("sesi scan #7")
    assert [r.getMessage() for r in caplog.records if r.name == "hero.memori"] == [
        "[Memori] sesi scan #7 selesai: rss=321 MB puncak=655 MB"
    ]


def test_m03_ingest_mencatat_memori_tanpa_nama_berkas(client: TestClient, monkeypatch, caplog):
    monkeypatch.setattr(memori, "baca_rss_mb", lambda: (100.0, 200.0))
    with caplog.at_level(logging.INFO, logger="hero.memori"):
        r = client.post(
            "/api/v1/ingest/upload-pdf",
            files=[("files", ("nama_rahasia_rekaan.pdf", make_pdf("m03"), "application/pdf"))],
            data=FORM,
        )
    assert r.json()["success_count"] == 1, r.text
    baris = [x.getMessage() for x in caplog.records if x.name == "hero.memori"]
    assert len(baris) == 1 and baris[0].startswith("[Memori] ingest berkas (job #")
    assert "rahasia" not in baris[0]


# ---------------------------------------------------------------------------
# Berkas besar
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ukuran", [0, 1, 1024 * 1024, 2 * 1024 * 1024 + 7])
def test_m04_hash_bertahap_sama_dengan_hash_utuh(tmp_path, ukuran):
    isi = (b"rekaan-" * (ukuran // 7 + 1))[:ukuran]
    p = tmp_path / "berkas.pdf"
    p.write_bytes(isi)
    assert sha256_berkas(p) == hashlib.sha256(isi).hexdigest()


def test_m05_aliran_pdf_ditutup_juga_saat_berkas_rusak(monkeypatch):
    dibuat: list = []

    class AliranTercatat(io.BytesIO):
        def __init__(self, isi):
            super().__init__(isi)
            dibuat.append(self)

    tiruan = type("io_tiruan", (), {"BytesIO": AliranTercatat})
    monkeypatch.setattr(file_validation, "io", tiruan)
    monkeypatch.setattr(metadata_extraction_service, "io", tiruan)
    pdf = make_pdf("Pasal 1 rekaan")

    assert validate_pdf("a.pdf", pdf, 10**7).jumlah_halaman == 1
    with pytest.raises(FileValidationError):
        validate_pdf("a.pdf", b"%PDF-1.4 rusak", 10**7)
    assert metadata_extraction_service.extract_metadata_from_pdf_content(pdf, "a.pdf")["page_count"] == 1
    assert len(dibuat) == 3 and all(a.closed for a in dibuat)


def test_m06_galat_baca_unggahan_tidak_meninggalkan_jejak(client: TestClient, db_session: Session, monkeypatch):
    """
    Semua berkas unggahan dibaca SEBELUM job dibuat: bila satu berkas gagal dibaca, tidak ada job yang tertinggal
    `berjalan` dan tidak ada dokumen yang terlanjur tersimpan. (Membaca satu per satu menghemat memori tetapi
    melanggar ini.)
    """
    asli = tempfile.SpooledTemporaryFile.read
    dibaca: list = []

    def rusak(self, *a):
        if not a:  # read() utuh milik router, bukan pembacaan bertahap
            dibaca.append(1)
            if len(dibaca) == 2:
                raise OSError("disk rekaan rusak")
        return asli(self, *a)

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "read", rusak)
    with pytest.raises(OSError, match="disk rekaan rusak"):
        client.post(
            "/api/v1/ingest/upload-pdf",
            files=[("files", (f"b{i}.pdf", make_pdf(f"m06 {i}"), "application/pdf")) for i in range(2)],
            data=FORM,
        )
    db_session.rollback()
    assert db_session.query(JobIngest).count() == 0
    assert db_session.query(Document).count() == 0


class _Aliran(httpx.SyncByteStream):
    def __init__(self, blok: int):
        self.blok, self.terkirim = blok, 0

    def __iter__(self):
        for _ in range(self.blok):
            self.terkirim += 1
            yield b"x" * 65536


@pytest.mark.parametrize("modul, kelas", [
    (onedrive_share, "OneDriveShareCrawler"),
    (jdih_api, "JdihApiCrawler"),
    (sharepoint_postback, "SharepointPostbackCrawler"),
])
def test_m07_unduhan_berhenti_saat_melewati_batas(monkeypatch, modul, kelas):
    batas = 10 * 65536
    aliran = _Aliran(1000)
    header: dict = {}
    asli = httpx.Client
    monkeypatch.setattr(modul.httpx, "Client", lambda **k: asli(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=aliran, headers=header))))
    monkeypatch.setattr(onedrive_share.OneDriveShareCrawler, "_shared_cookies", {"a": "b"})
    crawler = getattr(modul, kelas)(delay_seconds=0, allow_private=True)

    with pytest.raises(FetchTooLargeError, match=f"melebihi batas maksimal {batas} bytes"):
        crawler.fetch("https://rekaan.go.id/a.pdf", max_bytes=batas)
    assert aliran.terkirim <= 12  # bukan 1000

    # Content-Length sudah melebihi batas: ditolak tanpa membaca isi
    aliran.terkirim = 0
    header["content-length"] = "65536000"
    with pytest.raises(FetchTooLargeError, match="65536000 bytes"):
        crawler.fetch("https://rekaan.go.id/a.pdf", max_bytes=batas)
    assert aliran.terkirim == 0

    # Di bawah batas: isi utuh
    aliran.blok = 3
    header.clear()
    assert crawler.fetch("https://rekaan.go.id/a.pdf", max_bytes=batas).content == b"x" * (3 * 65536)


# ---------------------------------------------------------------------------
# Kueri banyak baris
# ---------------------------------------------------------------------------

def _dok(db: Session, i: int) -> int:
    d = Document(
        title=f"POJK Rekaan {i}", regulation_number=f"{i}/POJK.01/2026", regulation_type="POJK",
        release_date=date(2026, 1, 1), regulation_year=2026, file_path_pdf=f"kb/{i}.pdf",
        file_hash=f"hash_memori_{i}", file_size_bytes=100 + i, standardized_filename=f"{i}.pdf",
        access_classification=KlasifikasiAkses.publik, document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku, processing_status=StatusPemrosesan.terindeks,
        is_active=True, full_text=f"teks utuh rekaan {i}",
    )
    db.add(d)
    db.commit()
    return d.id


def test_m08_kueri_banyak_dokumen_tanpa_teks_besar(db_session: Session):
    _dok(db_session, 1)
    db_session.expunge_all()
    d = db_session.query(Document).options(*tanpa_teks_besar()).one()
    assert {"full_text", "search_vector"} <= inspect(d).unloaded
    assert d.full_text == "teks utuh rekaan 1"  # tetap bisa diakses (dimuat saat dibaca)


def test_m09_riwayat_analisa_tidak_memuat_jawaban_mentah(client: TestClient, db_session: Session):
    doc_id = _dok(db_session, 1)
    run_id = record_run(
        db_session, doc_id, JenisAnalisa.analisa, ModeAnalisa.deterministik, ModeAnalisa.deterministik,
        "ml", False, {}, "h", "f", 200, result_raw={"ringkasan": "rekaan"},
    )
    db_session.expunge_all()
    doc = db_session.get(Document, doc_id)
    dimuat: list = []
    from sqlalchemy import event

    def catat(conn, cursor, statement, *a):
        dimuat.append(statement)

    event.listen(db_session.get_bind(), "before_cursor_execute", catat)
    try:
        daftar = get_analysis_runs_list(db_session, doc)
    finally:
        event.remove(db_session.get_bind(), "before_cursor_execute", catat)
    assert [i["run_id"] for i in daftar["items"]] == [run_id]
    kueri_run = [s for s in dimuat if "FROM analysis_runs" in s and "count(" not in s]
    assert kueri_run and not any("analysis_runs.result AS" in s for s in kueri_run)

    # Detail tetap memuat jawaban mentah
    rinci = client.get(f"/api/v1/documents/{doc_id}/analisa/riwayat/{run_id}").json()
    assert rinci["hasil"]["ringkasan"] == "rekaan"
    assert db_session.get(AnalysisRun, run_id).result == {"ringkasan": "rekaan"}


def test_m13_recompute_dan_sinkron_relasi_mencatat_memori(client: TestClient, db_session: Session, monkeypatch):
    """Kedua jalur yang memproses banyak dokumen mencatat `[Memori]` dengan jumlah dokumen, tanpa isi dokumen."""
    ids = [_dok(db_session, i) for i in (1, 2, 3)]
    for doc_id in ids:
        doc = db_session.get(Document, doc_id)
        doc.identity_key = f"POJK|{doc_id}|2026"
        doc.status_source = "tanggal_berlaku"
        doc.effective_date = date(2026, 1, 1) if doc_id != ids[2] else None  # dok ke-3 tidak ikut recompute
    db_session.commit()

    dicatat: list = []
    monkeypatch.setattr("app.routers.internal.catat_memori", dicatat.append)
    monkeypatch.setattr("app.services.version_service.catat_memori", dicatat.append)
    kepala = {"X-Internal-API-Key": settings.internal_api_key}

    r = client.post("/api/v1/internal/documents/status/recompute", headers=kepala)
    assert r.status_code == 200 and r.json()["diperiksa"] == 2, r.text
    assert dicatat == ["recompute status (2 dok)"]

    dicatat.clear()
    r = client.post(
        "/api/v1/internal/relations",
        json={"relations": [{"src": f"POJK|{ids[1]}|2026", "dst": f"POJK|{ids[0]}|2026", "rel": "MENGUBAH", "sebagian": 0}],
              "replace_all": False},
        headers=kepala,
    )
    assert r.status_code == 200 and r.json()["inserted"] == 1, r.text
    assert dicatat == ["sinkron relasi (2 dok)"]


# ---------------------------------------------------------------------------
# Job analisa
# ---------------------------------------------------------------------------

async def _hasil(nilai):
    return {"nilai": nilai}


async def _tunggu(store: _AnalisaJobStore):
    while store._tasks:
        await asyncio.sleep(0.01)


def test_m10_jumlah_job_selesai_dibatasi_yang_berjalan_aman(monkeypatch):
    monkeypatch.setattr(_AnalisaJobStore, "_MAKS_SELESAI", 3)

    async def alur():
        store = _AnalisaJobStore()
        buka = asyncio.Event()

        async def lambat():
            await buka.wait()
            return {"nilai": "lambat"}

        id_lambat = await store.mulai(lambat, 1, "ai")
        ids = []
        for i in range(6):
            ids.append(await store.mulai(lambda i=i: _hasil(i), 1, "ai"))
            while len(store._tasks) > 1:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.02)  # cap waktu selesai berbeda
        assert store._jobs[id_lambat]["status"] == "berjalan"
        assert [j for j in ids if j in store._jobs] == ids[-3:]

        buka.set()
        await _tunggu(store)
        # dimulai paling awal tetapi selesai paling akhir: hasilnya tetap tersedia
        assert (await store.get(id_lambat))["hasil"] == {"nilai": "lambat"}
        assert len(store._jobs) == 3

    asyncio.run(alur())


def test_m11_job_kedaluwarsa_terbuang_tanpa_pernah_diambil(monkeypatch):
    monkeypatch.setattr(_AnalisaJobStore, "_TTL_DETIK", 0.3)

    async def alur():
        store = _AnalisaJobStore()
        job_id = await store.mulai(lambda: _hasil(1), 1, "ai")
        await _tunggu(store)
        assert job_id in store._jobs
        # pembersihan terjadwal sendiri (TTL + 1 detik), tanpa get()/mulai() berikutnya
        await asyncio.sleep(1.6)
        assert store._jobs == {}

    asyncio.run(alur())


def test_m12_job_lama_terbuang_saat_job_lain_selesai():
    async def alur():
        store = _AnalisaJobStore()
        gerbang = asyncio.Event()

        async def kerja():
            await gerbang.wait()
            return {}

        await store.mulai(kerja, 1, "ai")
        store._jobs["lama"] = {"status": "selesai", "mulai": time.time() - 3700, "hasil": {}}
        gerbang.set()
        await _tunggu(store)
        assert "lama" not in store._jobs and len(store._jobs) == 1

    asyncio.run(alur())
