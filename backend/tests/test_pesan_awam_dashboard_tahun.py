"""
tests/test_pesan_awam_dashboard_tahun.py
Permintaan FE (6 Des):
1. Pesan kegagalan "percobaan ekstraksi habis" merujuk tombol "Proses Ulang" (bukan "Coba Lagi").
2. Dashboard kb.by_year: maks 15 tahun terbaru yang terisi (urut menurun) + satu item year=null
   "Belum diketahui" di akhir bila ada; dokumen nonaktif / draf tidak dihitung.
3. Unggah draf yang sama dengan draf AKTIF -> pesan awam "Draft #<id>"; KB -> KB aktif tetap pesan lama.
Semua data rekaan.
"""
import io
import uuid
from typing import Optional

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import Document
from app.models.enums import (
    KlasifikasiAkses,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
)
from app.models.ingest_failure import IngestFailure
from tests.conftest import make_pdf

INTERNAL_HEADERS = {"X-Internal-API-Key": settings.internal_api_key}
UPLOAD_URL = "/api/v1/ingest/upload-pdf"


def _dokumen(
    tahun: Optional[int],
    *,
    peran: PeranDokumen = PeranDokumen.corpus_eksisting,
    aktif: bool = True,
    attempts: int = 0,
) -> Document:
    uid = uuid.uuid4().hex[:10]
    return Document(
        title=f"Dokumen Rekaan {uid}",
        regulation_number=f"REKAAN/{uid}",
        regulation_year=tahun,
        release_date=None,
        file_path_pdf=f"pdf/_inbox/rekaan_{uid}.pdf",
        file_hash=f"hash_rekaan_{uid}",
        file_size_bytes=1000,
        standardized_filename=f"rekaan_{uid}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=peran,
        processing_status=StatusPemrosesan.diterima,
        status_keberlakuan=StatusKeberlakuan.tidak_diketahui,
        extraction_attempts=attempts,
        is_active=aktif,
    )


# ---------------------------------------------------------------------------
# 1. Pesan percobaan ekstraksi habis
# ---------------------------------------------------------------------------
def test_pesan_percobaan_ekstraksi_habis_proses_ulang(client: TestClient, db_session: Session):
    doc = _dokumen(2024, attempts=settings.extraction_max_attempts)
    db_session.add(doc)
    db_session.commit()

    resp = client.post("/api/v1/internal/extraction/claim?limit=10", headers=INTERNAL_HEADERS)
    assert resp.status_code == 200, resp.text

    fail = db_session.query(IngestFailure).filter(IngestFailure.document_id == doc.id).one()
    assert fail.reason_code == "percobaan_ekstraksi_habis"
    assert "Proses Ulang" in fail.message
    assert "Coba Lagi" not in fail.message
    assert "Riwayat & Kegagalan" in fail.message


# ---------------------------------------------------------------------------
# 2. Dashboard by_year
# ---------------------------------------------------------------------------
def test_dashboard_by_year_15_tahun_plus_tanpa_tahun(client: TestClient, db_session: Session):
    # 17 tahun berbeda (2010..2026), 2026 berisi 2 dokumen
    docs = [_dokumen(t) for t in range(2010, 2027)] + [_dokumen(2026)]
    # 3 dokumen tanpa tahun
    docs += [_dokumen(None) for _ in range(3)]
    # Tidak dihitung: nonaktif dan draf (bertahun maupun tanpa tahun)
    docs += [
        _dokumen(2030, aktif=False),
        _dokumen(None, aktif=False),
        _dokumen(2031, peran=PeranDokumen.draft_kajian),
        _dokumen(None, peran=PeranDokumen.draft_kajian),
    ]
    db_session.add_all(docs)
    db_session.commit()

    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200, resp.text
    by_year = resp.json()["kb"]["by_year"]

    assert len(by_year) == 16
    bertahun = by_year[:15]
    assert [i["year"] for i in bertahun] == list(range(2026, 2011, -1))
    assert all(i["label"] == str(i["year"]) for i in bertahun)
    assert bertahun[0]["count"] == 2
    assert all(i["count"] == 1 for i in bertahun[1:])
    assert by_year[-1] == {"year": None, "label": "Belum diketahui", "count": 3}
    assert sum(1 for i in by_year if i["year"] is None) == 1


def test_dashboard_by_year_tanpa_dokumen_null_tidak_ada_item_null(client: TestClient, db_session: Session):
    docs = [_dokumen(t) for t in (2020, 2021, 2022)]
    # Dokumen tanpa tahun yang nonaktif / draf tidak memunculkan item null
    docs += [_dokumen(None, aktif=False), _dokumen(None, peran=PeranDokumen.draft_kajian)]
    db_session.add_all(docs)
    db_session.commit()

    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200, resp.text
    by_year = resp.json()["kb"]["by_year"]
    assert by_year == [
        {"year": 2022, "label": "2022", "count": 1},
        {"year": 2021, "label": "2021", "count": 1},
        {"year": 2020, "label": "2020", "count": 1},
    ]


# ---------------------------------------------------------------------------
# 3. Pesan duplikat
# ---------------------------------------------------------------------------
@pytest.fixture
def _tanpa_validasi_isi(monkeypatch):
    monkeypatch.setattr(settings, "validasi_isi_regulasi", False)


def _unggah(client: TestClient, pdf: bytes, peran: str, nama: str, **data_tambahan) -> dict:
    data = {"access_classification": "publik", "document_role": peran}
    data.update(data_tambahan)
    resp = client.post(UPLOAD_URL, files=[("files", (nama, io.BytesIO(pdf), "application/pdf"))], data=data)
    assert resp.status_code == 200, resp.text
    details = resp.json()["details"]
    assert len(details) == 1
    return details[0]


def test_duplikat_draf_aktif_pesan_awam(client: TestClient, db_session: Session, _tanpa_validasi_isi):
    pdf = make_pdf("Draf rekaan pesan awam duplikat")
    awal = _unggah(client, pdf, "draft_kajian", "Draf_Rekaan_Awam.pdf")
    assert awal["status"] == "success"
    draf_id = awal["document_id"]

    d = _unggah(client, pdf, "draft_kajian", "Draf_Rekaan_Awam.pdf")
    assert d["status"] == "duplicate"
    assert d["reason_code"] == "duplikat"
    assert d["duplicate_of_document_id"] == draf_id
    assert d["message"] == (
        f"Berkas ini sama persis dengan Draft #{draf_id} (Draf_Rekaan_Awam) yang sudah ada. "
        "Buka draft tersebut untuk melihat hasil analisanya."
    )
    assert f"Draft #{draf_id}" in d["message"]
    assert "SHA-256" not in d["message"]
    assert d["duplikat_peran"] == "draft_kajian"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is False


def test_duplikat_kb_aktif_pesan_lama(client: TestClient, db_session: Session, _tanpa_validasi_isi):
    pdf = make_pdf("Dokumen KB rekaan pesan lama duplikat")
    awal = _unggah(client, pdf, "corpus_eksisting", "KB_Rekaan.pdf", title="POJK Rekaan 77 Tahun 2026")
    kb_id = awal["document_id"]

    d = _unggah(client, pdf, "corpus_eksisting", "KB_Rekaan.pdf")
    assert d["status"] == "duplicate"
    assert d["reason_code"] == "duplikat"
    assert d["message"] == (
        f"Dokumen duplikat: hash SHA-256 dan ukuran {len(pdf)} byte "
        f"sama dengan dokumen ID {kb_id} (POJK Rekaan 77 Tahun 2026)."
    )
    assert d["duplikat_peran"] == "corpus_eksisting"
    assert d["duplikat_aktif"] is True
    assert d["diaktifkan_kembali"] is False
