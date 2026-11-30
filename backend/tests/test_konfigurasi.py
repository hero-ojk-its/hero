"""
tests/test_konfigurasi.py
GET /api/v1/konfigurasi — konfigurasi publik untuk frontend (batas unggah, status login, versi).
Data rekaan; nilai diubah lewat monkeypatch `settings`.
"""
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.services import file_validation
from app.services.file_validation import FORMAT_UNGGAH_DITERIMA, FileRejectCode, FileValidationError, validate_pdf

URL = "/api/v1/konfigurasi"


def test_k01_publik_tanpa_token_nilai_mengikuti_settings(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    resp = client.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {
        "unggah": {
            "max_upload_mb": settings.max_upload_mb,
            "max_fetch_mb": settings.max_fetch_mb,
            "format_diterima": list(FORMAT_UNGGAH_DITERIMA),
        },
        "auth_enabled": settings.auth_enabled,
        "versi_api": settings.app_version,
    }

    monkeypatch.setattr(settings, "max_upload_mb", 37)
    monkeypatch.setattr(settings, "max_fetch_mb", 211)
    monkeypatch.setattr(settings, "app_version", "9.8.7-rekaan")
    data = client.get(URL).json()
    assert data["unggah"]["max_upload_mb"] == 37
    assert data["unggah"]["max_fetch_mb"] == 211
    assert data["versi_api"] == "9.8.7-rekaan"
    assert data["auth_enabled"] is False


def test_k02_auth_aktif_tetap_200_tanpa_token(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    resp = client.get(URL)
    assert resp.status_code == 200
    assert resp.json()["auth_enabled"] is True
    # token rusak pun tidak membuat endpoint publik ini menolak
    assert client.get(URL, headers={"Authorization": "Bearer token-rekaan-rusak"}).status_code == 200


def test_k03_hanya_kunci_terdokumentasi_tanpa_rahasia(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    rekaan = {
        "ml_service_url": "http://ml-rahasia-rekaan.internal:8100",
        "database_url": "postgresql+psycopg://u:sandi-db-rekaan@db-rahasia-rekaan:5432/db_rekaan",
        "postgres_password": "sandi-postgres-rekaan-7731",
        "internal_api_key": "kunci-internal-rekaan-9f3e2d1c0b",
        "secret_key": "rahasia-jwt-rekaan-5e4d3c2b1a",
        "storage_path": "/srv/penyimpanan-rekaan",
        "cors_origins": "https://asal-rekaan.example",
    }
    for nama, nilai in rekaan.items():
        monkeypatch.setattr(settings, nama, nilai)

    resp = client.get(URL)
    assert resp.status_code == 200
    data = resp.json()
    assert set(data) == {"unggah", "auth_enabled", "versi_api"}
    assert set(data["unggah"]) == {"max_upload_mb", "max_fetch_mb", "format_diterima"}
    teks = resp.text
    for nilai in rekaan.values():
        assert nilai not in teks
    for potongan in ("rekaan.internal", "sandi", "kunci-internal", "rahasia", "/srv/", "http://", "https://"):
        assert potongan not in teks


def test_k04_format_diterima_sama_dengan_validasi_unggah(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    assert client.get(URL).json()["unggah"]["format_diterima"] == ["pdf"]

    # ekstensi di luar daftar ditolak validasi unggah dengan alasan ekstensi
    with pytest.raises(FileValidationError) as exc:
        validate_pdf("dokumen_rekaan.docx", b"%PDF-1.4 isi rekaan", 10_000)
    assert exc.value.code == FileRejectCode.format_tidak_didukung
    assert "Hanya berkas PDF" in exc.value.message

    # konstanta yang sama menggerakkan endpoint DAN validasi: ekstensi tambahan lolos pemeriksaan ekstensi
    # (lalu gagal di pemeriksaan isi PDF, bukan di ekstensi)
    monkeypatch.setattr(file_validation, "FORMAT_UNGGAH_DITERIMA", ("pdf", "txt"))
    with pytest.raises(FileValidationError) as exc:
        validate_pdf("catatan_rekaan.TXT", b"bukan pdf rekaan", 10_000)
    assert exc.value.code == FileRejectCode.format_tidak_didukung
    assert "bukan PDF yang valid" in exc.value.message


def test_k05_batas_unggah_sama_dengan_validasi(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    assert client.get(URL).json()["unggah"]["max_upload_mb"] == 1
    with pytest.raises(FileValidationError) as exc:
        validate_pdf("besar_rekaan.pdf", b"%PDF-" + b"0" * (1024 * 1024), settings.max_upload_bytes)
    assert exc.value.code == FileRejectCode.ukuran_melebihi_batas
    assert "1 MB" in exc.value.message


def test_k06_cors(client: TestClient):
    resp = client.get(URL, headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") in ("*", "http://localhost:5173")
