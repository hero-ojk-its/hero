"""
Tanggal Catatan Dinas harmonisasi: bila isian tanggal kosong, ekspor memakai tanggal hari ini (WIB),
sama dengan Draft Tanggapan PoV sejak UAT 4.13 (#319), bukan titik-titik "…". Bila diisi, tanggal pengguna
dipakai. Waktu dibekukan lewat helper PoV yang dipakai ulang (tanggal_bawaan_hari_ini). Data rekaan, tanpa ML.
"""
import re
from datetime import date

import docx
import io
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services import tanggapan_pov_export_service as pov
from tests.test_ekspor_catatan_dinas import (  # noqa: F401 (setup_ml_env: fixture autouse)
    create_test_doc,
    extract_pdf_text,
    seed_harmonisasi_result,
    setup_ml_env,
)

HARI_INI = date(2026, 12, 20)


@pytest.fixture
def draft(db_session: Session):
    d = create_test_doc(title="Draf Rekaan Tanggal Catatan Dinas")
    db_session.add(d)
    db_session.commit()
    seed_harmonisasi_result(db_session, d, {"versi": "1.0", "temuan": []})
    return d


@pytest.fixture(autouse=True)
def hari_ini_beku(monkeypatch):
    monkeypatch.setattr(pov, "tanggal_bawaan_hari_ini", lambda: HARI_INI)


def _ekspor(client: TestClient, doc_id: int, **body) -> bytes:
    resp = client.post(f"/api/v1/documents/{doc_id}/harmonisasi/ekspor/catatan-dinas", json=body)
    assert resp.status_code == 200, resp.text
    return resp.content


def _tanggal_docx(isi: bytes) -> str:
    """Nilai sel terakhir pada baris identitas 'Tanggal' (posisi tanggal di kop)."""
    dokumen = docx.Document(io.BytesIO(isi))
    for tbl in dokumen.tables:
        for row in tbl.rows:
            if row.cells and row.cells[0].text.strip() == "Tanggal":
                return row.cells[-1].text.strip()
    raise AssertionError("Baris 'Tanggal' tidak ditemukan di DOCX")


def test_tanggal_kosong_docx_pakai_hari_ini_wib(client: TestClient, draft):
    assert _tanggal_docx(_ekspor(client, draft.id, format="docx")) == "20 Desember 2026"


def test_tanggal_kosong_pdf_pakai_hari_ini_wib(client: TestClient, draft):
    teks = extract_pdf_text(_ekspor(client, draft.id, format="pdf"))
    assert "20 Desember 2026" in teks
    assert not re.search(r"Tanggal\s*:?\s*…", teks)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_tanggal_diisi_tetap_dipakai(client: TestClient, draft, fmt):
    isi = _ekspor(client, draft.id, format=fmt, tanggal="2026-11-13")
    if fmt == "docx":
        assert _tanggal_docx(isi) == "13 November 2026"
    else:
        teks = extract_pdf_text(isi)
        assert "13 November 2026" in teks
        assert "20 Desember 2026" not in teks
