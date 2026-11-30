"""
tests/test_gateway_galat_ml.py
Galat gerbang layanan analisa (ML) saat jawaban bukan JSON — pelajaran insiden 502 `pov.yaml` (30 Nov):
- 502 `layanan_analisa_jawaban_tidak_valid` tetap, ditambah `status_layanan` (status HTTP asli layanan analisa)
  dan pesan yang membedakan crash (>= 500) dari jawaban non-JSON lain;
- isi jawaban layanan analisa hanya masuk log (cuplikan maks 300 karakter), tidak ke klien;
- JSON berstatus galat tetap diteruskan apa adanya; 502 tidak memicu fallback cache analisa (hanya 503/504).

Semua data REKAAN; layanan ML diganti httpx.MockTransport (pola tests/test_gateway_tanggapan_pov.py).
"""
from datetime import date, datetime, timezone
import logging
import re
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.routers.ml_gateway import ML_CUPLIKAN_LOG_MAKS, get_ml_client

KODE = "layanan_analisa_jawaban_tidak_valid"
TRACEBACK_POV = (
    "Traceback (most recent call last):\n"
    '  File "/opt/hero/app/hero/tanggapan/pov.py", line 41, in muat_profil\n'
    "    with open(path) as f:\n"
    "FileNotFoundError: [Errno 2] No such file or directory: '/opt/hero/config/pov.yaml'\n"
)


@pytest.fixture(autouse=True)
def pengaturan_ml(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "ml_cache_enabled", True)
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    # conftest menjalankan `alembic upgrade` di proses tes; alembic/env.py memanggil fileConfig() yang
    # mematikan logger yang sudah ada (disable_existing_loggers=True), termasuk "hero". Hidupkan lagi
    # selama tes ini agar caplog menerima log gerbang.
    monkeypatch.setattr(logging.getLogger("hero"), "disabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


def _pasang_ml(handler) -> None:
    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _jawab(status_code: int, isi: str, content_type: str = "text/plain; charset=utf-8"):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, content=isi.encode("utf-8"), headers={"content-type": content_type})
    return handler


def _dok(db: Session, judul: str = "POJK Rekaan Galat Gerbang", peran: PeranDokumen = PeranDokumen.corpus_eksisting) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title=judul,
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_galat_ml_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=peran,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
        full_text=f"Isi teks rekaan {judul}",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _log_galat(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if "bukan JSON" in r.getMessage()]


def _cuplikan(baris: str) -> str:
    cocok = re.search(r'cuplikan="(.*)"$', baris)
    assert cocok, baris
    return cocok.group(1)


# ---------------------------------------------------------------------------
# 5xx teks biasa (insiden pov.yaml)
# ---------------------------------------------------------------------------

def test_g01_ml_500_teks_profil_tanggapan(client: TestClient, caplog: pytest.LogCaptureFixture):
    _pasang_ml(_jawab(500, TRACEBACK_POV))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/tanggapan/profil")

    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail == {
        "code": KODE,
        "message": "Layanan analisa mengalami galat internal (HTTP 500) dan tidak mengirim jawaban JSON. "
        "Periksa log layanan analisa.",
        "status_layanan": 500,
    }
    for rahasia in ("/opt/hero", "Traceback", "pov.yaml", "FileNotFoundError"):
        assert rahasia not in resp.text

    baris = _log_galat(caplog)
    assert len(baris) == 1
    log = baris[0]
    assert "\n" not in log
    assert "GET /tanggapan/profil" in log
    assert "ml-test" not in log  # path tanpa host
    assert "status_layanan=500" in log
    assert "content-type=text/plain; charset=utf-8" in log
    cuplikan = _cuplikan(log)
    assert cuplikan.startswith("Traceback (most recent call last): File \"/opt/hero/app/hero/tanggapan/pov.py\"")
    assert "/opt/hero/config/pov.yaml" in cuplikan
    assert "  " not in cuplikan  # whitespace dirapatkan


@pytest.mark.parametrize("status_ml", [500, 503])
def test_g02_ml_5xx_teks_endpoint_lain(client: TestClient, caplog: pytest.LogCaptureFixture, status_ml: int):
    _pasang_ml(_jawab(status_ml, "Internal Server Error"))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/health")
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail["code"] == KODE
    assert detail["status_layanan"] == status_ml
    assert f"HTTP {status_ml}" in detail["message"] and "galat internal" in detail["message"]
    assert "Internal Server Error" not in resp.text
    assert any(f"GET /health status_layanan={status_ml}" in b for b in _log_galat(caplog))


# ---------------------------------------------------------------------------
# Non-JSON lain
# ---------------------------------------------------------------------------

def test_g03_ml_200_bukan_json(client: TestClient, caplog: pytest.LogCaptureFixture):
    _pasang_ml(_jawab(200, "ok, bukan json", "text/plain"))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/tanggapan/profil")
    assert resp.status_code == 502
    assert resp.json()["detail"] == {
        "code": KODE,
        "message": "Jawaban dari layanan analisa (HTTP 200) bukan format JSON valid.",
        "status_layanan": 200,
    }
    assert "bukan json" not in resp.text
    log = _log_galat(caplog)[0]
    assert "status_layanan=200" in log and _cuplikan(log) == "ok, bukan json"


def test_g04_ml_404_html_bukan_json(client: TestClient):
    _pasang_ml(_jawab(404, "<html><body>Not Found</body></html>", "text/html"))
    resp = client.get("/api/v1/ml/health")
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail["code"] == KODE and detail["status_layanan"] == 404
    assert detail["message"] == "Jawaban dari layanan analisa (HTTP 404) bukan format JSON valid."


def test_g05_ml_502_html_seperti_t17(client: TestClient, db_session: Session):
    draft = _dok(db_session, "Draft Rekaan G05", peran=PeranDokumen.draft_kajian)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="<html>Bad Gateway</html>")

    _pasang_ml(handler)
    resp = client.post(f"/api/v1/ml/tanggapan/{draft.id}")
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail["code"] == KODE
    assert detail["status_layanan"] == 502
    assert "HTTP 502" in detail["message"]
    assert "Bad Gateway" not in resp.text


# ---------------------------------------------------------------------------
# Log: batas cuplikan & isi tidak terbaca
# ---------------------------------------------------------------------------

def test_g06_cuplikan_log_maks_300(client: TestClient, caplog: pytest.LogCaptureFixture):
    assert ML_CUPLIKAN_LOG_MAKS == 300
    isi = ("baris galat rekaan\n\t" * 600)[:10_000]
    assert len(isi) == 10_000
    _pasang_ml(_jawab(500, isi))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/tanggapan/profil")
    assert resp.status_code == 502
    log = _log_galat(caplog)[0]
    cuplikan = _cuplikan(log)
    assert len(cuplikan) == 300
    assert cuplikan.startswith("baris galat rekaan baris galat rekaan")
    assert "\n" not in log and "\t" not in log
    assert len(log) < 500


def test_g07_isi_kosong_dan_tidak_terdekode(client: TestClient, caplog: pytest.LogCaptureFixture):
    _pasang_ml(_jawab(500, "", "text/plain"))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/health")
    assert resp.status_code == 502 and resp.json()["detail"]["status_layanan"] == 500
    assert _log_galat(caplog)[-1].endswith("cuplikan=(kosong)")

    # charset tidak dikenal + byte tidak valid: respons tetap 502 berformat sama (httpx mendekode dengan pengganti)
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"\xff\xfe galat", headers={"content-type": "text/plain; charset=tidak-ada-x"})

    _pasang_ml(handler)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/health")
    assert resp.status_code == 502
    assert resp.json()["detail"]["code"] == KODE and resp.json()["detail"]["status_layanan"] == 500
    log = _log_galat(caplog)[-1]
    assert "status_layanan=500" in log and "content-type=text/plain; charset=tidak-ada-x" in log


# ---------------------------------------------------------------------------
# Perilaku lama yang tidak berubah
# ---------------------------------------------------------------------------

def test_g08_ml_500_json_diteruskan_apa_adanya(client: TestClient, caplog: pytest.LogCaptureFixture):
    _pasang_ml(lambda request: httpx.Response(500, json={"detail": "galat internal ML rekaan"}))
    with caplog.at_level(logging.WARNING, logger="hero"):
        resp = client.get("/api/v1/ml/tanggapan/profil")
        resp_health = client.get("/api/v1/ml/health")
    assert resp.status_code == 500
    assert resp.json() == {"detail": "galat internal ML rekaan"}
    assert resp_health.status_code == 500
    assert _log_galat(caplog) == []


def test_g09_502_tidak_memicu_fallback_cache_analisa(client: TestClient, db_session: Session):
    """Fallback cache basi hanya untuk 503/504; jawaban non-JSON tetap 502 walau hasil tersimpan ada."""
    doc = _dok(db_session, "POJK Rekaan G09")
    _pasang_ml(lambda request: httpx.Response(200, json={"mode_dipakai": "deterministik", "ringkasan": "Hasil Awal"}))
    assert client.get(f"/api/v1/ml/analisa/{doc.id}").status_code == 200

    doc.extracted_at = datetime(2026, 11, 30, 0, 0, 0, tzinfo=timezone.utc)  # cache menjadi basi
    db_session.commit()
    _pasang_ml(_jawab(500, TRACEBACK_POV))
    resp = client.get(f"/api/v1/ml/analisa/{doc.id}")
    assert resp.status_code == 502
    assert resp.json()["detail"]["code"] == KODE
    assert resp.json()["detail"]["status_layanan"] == 500

    # pembanding: ConnectError (503) tetap memakai cache basi
    def putus(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("ML rekaan mati")

    _pasang_ml(putus)
    resp = client.get(f"/api/v1/ml/analisa/{doc.id}")
    assert resp.status_code == 200
    assert resp.json()["cache"]["basi"] is True
    assert resp.json()["ringkasan"] == "Hasil Awal"


def test_g10_cors_pada_respons_502(client: TestClient):
    _pasang_ml(_jawab(500, TRACEBACK_POV))
    resp = client.get("/api/v1/ml/tanggapan/profil", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 502
    assert resp.headers.get("access-control-allow-origin") in ("*", "http://localhost:5173")


def test_g11_cuplikan_tidak_pernah_melempar():
    """Pembacaan isi untuk log yang gagal (mis. decoding) dicatat tanpa cuplikan, tanpa exception baru."""
    from app.routers.ml_gateway import _cuplikan_jawaban_ml

    class _JawabanRusak:
        @property
        def text(self) -> str:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "byte rekaan tidak valid")

    assert _cuplikan_jawaban_ml(_JawabanRusak()) == "(tidak dapat dibaca)"
    assert _cuplikan_jawaban_ml(httpx.Response(500, text="  a\n\n b\t c  ")) == '"a b c"'
    assert _cuplikan_jawaban_ml(httpx.Response(500, text=" \n ")) == "(kosong)"
