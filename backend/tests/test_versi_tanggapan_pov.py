"""
tests/test_versi_tanggapan_pov.py
Pengujian versi draft tanggapan PoV (#80, US-56) — opsi A: tanggapan analis per pasal (`sudah`):
- POST /api/v1/ml/tanggapan/{document_id}/versi
- GET  /api/v1/ml/tanggapan/{document_id}/versi?profil=
- GET  /api/v1/ml/tanggapan/{document_id}/versi/{nomor_versi}?profil=
- POST /api/v1/ml/tanggapan/{document_id}/ekspor?versi=

Semua data REKAAN; layanan ML diganti httpx.MockTransport (pola tests/test_ekspor_tanggapan_pov.py).
"""
from datetime import date, datetime, timedelta, timezone
import json
import threading
import time
import uuid
from typing import Any, Optional

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.core.permissions import PeranPengguna
from app.main import app
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.draft_tanggapan_versi import DraftTanggapanVersi
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.models.user import User
from app.routers.auth import ALGORITHM
from app.routers.ml_gateway import get_ml_client
from app.services.audit_service import EXPORT_TANGGAPAN_POV, SIMPAN_VERSI_TANGGAPAN
from app.services import tanggapan_versi_service

PROFIL = "unit_bisnis_it"
SUDAH_1 = {"Pasal 5": "Tanggapan rekaan versi pertama untuk Pasal 5."}
SUDAH_2 = {
    "Pasal 5": "Tanggapan rekaan versi kedua untuk Pasal 5.",
    "Pasal 9": "Tanggapan rekaan untuk ketentuan peralihan Pasal 9.",
}


@pytest.fixture(autouse=True)
def pengaturan_ml(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


def _dok(
    db: Session,
    judul: str = "RANCANGAN POJK REKAAN TENTANG VERSI TANGGAPAN",
    *,
    peran: PeranDokumen = PeranDokumen.draft_kajian,
    akses: KlasifikasiAkses = KlasifikasiAkses.publik,
    aktif: bool = True,
) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title=judul,
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_versi_tpov_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=akses,
        document_role=peran,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=aktif,
        full_text=f"Isi teks rekaan {judul}",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _laporan(draft_id: int) -> dict[str, Any]:
    """Laporan tanggapan rekaan minimal berbentuk keluaran susun_tanggapan (pipeline/hero/tanggapan/pov.py)."""
    return {
        "versi": "0.1-rekaan",
        "profil": {"id": PROFIL, "nama": "Unit Bisnis IT"},
        "draft": {"judul": "RANCANGAN POJK REKAAN TENTANG VERSI TANGGAPAN", "pasal": 12, "document_id": draft_id},
        "surat": {
            "kepada": "Kepala Departemen Rekaan",
            "dari": "Analis Eksekutif Rekaan",
            "hal": "Tanggapan atas RANCANGAN POJK REKAAN TENTANG VERSI TANGGAPAN",
            "pembuka": "Bersama ini kami sampaikan tanggapan rekaan berikut:",
            "butir": [
                {"nomor": 1, "judul": "Latar Belakang", "isi": "Draft rekaan terdiri atas 12 pasal."},
                {"nomor": 2, "judul": "Pokok Tanggapan", "isi": "Terdapat 1 pasal yang perlu ditanggapi:", "pasal": [
                    {"pasal": "Pasal 5", "narasi": "Pasal 5 mengatur kewajiban rekaan.", "usulan": "Usulan rekaan.",
                     "temuan": None, "dasar": []},
                ]},
            ],
            "penutup": "Demikian kami sampaikan.",
        },
        "pasal_berdampak": [],
        "kelengkapan": {"wajib": 1, "sudah": 0, "belum": 1},
    }


def _pasang_ml(draft_id: int, tercatat: list[httpx.Request]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        tercatat.append(request)
        return httpx.Response(200, json=_laporan(draft_id))
    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _pengguna(db: Session, peran: PeranPengguna, nama: Optional[str] = None) -> User:
    u = User(username=f"vtpov_{uuid.uuid4().hex[:8]}", hashed_password="$2b$12$dummyhashversitanggapanpov",
             role=peran, is_active=True, nama_lengkap=nama)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _token(user: User) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    tok = jwt.encode({"sub": user.username, "exp": now + timedelta(hours=2), "iat": now},
                     settings.secret_key, algorithm=ALGORITHM)
    return {"Authorization": f"Bearer {tok}"}


def _url(document_id: int, akhiran: str = "") -> str:
    return f"/api/v1/ml/tanggapan/{document_id}/versi{akhiran}"


def _simpan(client: TestClient, document_id: int, sudah: dict[str, str], profil: str = PROFIL, **kw):
    return client.post(_url(document_id), json={"profil": profil, "sudah": sudah, **kw})


def _jumlah_versi(db: Session, document_id: int, profil: Optional[str] = None) -> int:
    db.expire_all()
    q = db.query(DraftTanggapanVersi).filter(DraftTanggapanVersi.document_id == document_id)
    if profil is not None:
        q = q.filter(DraftTanggapanVersi.profil == profil)
    return q.count()


def _audit(db: Session, action: str, document_id: int) -> list[AuditLog]:
    db.expire_all()
    return (
        db.query(AuditLog)
        .filter(AuditLog.action == action, AuditLog.target_resource == f"document:{document_id}")
        .order_by(AuditLog.id)
        .all()
    )


# ---------------------------------------------------------------------------
# Simpan versi
# ---------------------------------------------------------------------------

def test_v01_simpan_berurutan_dan_identik_tidak_membuat_versi(client: TestClient, db_session: Session):
    draft = _dok(db_session)

    r1 = _simpan(client, draft.id, SUDAH_1, catatan_versi="Draf awal rekaan")
    assert r1.status_code == 201, r1.text
    b1 = r1.json()
    assert b1["nomor_versi"] == 1 and b1["baru"] is True
    assert b1["profil"] == PROFIL
    assert b1["sudah"] == SUDAH_1
    assert b1["jumlah_pasal"] == 1
    assert b1["catatan_versi"] == "Draf awal rekaan"
    assert b1["dibuat_oleh"] is None  # auth mati
    assert b1["created_at"]

    r2 = _simpan(client, draft.id, SUDAH_2)
    assert r2.status_code == 201, r2.text
    assert r2.json()["nomor_versi"] == 2 and r2.json()["baru"] is True

    # identik dengan versi terakhir setelah strip kunci/nilai (urutan kunci berbeda) -> tidak ada versi baru
    identik = {f"  {k} ": f"\n{v}  " for k, v in reversed(list(SUDAH_2.items()))}
    r3 = _simpan(client, draft.id, identik, catatan_versi="catatan lain tidak membuat versi")
    assert r3.status_code == 200, r3.text
    b3 = r3.json()
    assert b3["baru"] is False
    assert b3["nomor_versi"] == 2
    assert b3["sudah"] == SUDAH_2
    assert b3["catatan_versi"] is None
    assert _jumlah_versi(db_session, draft.id) == 2

    # identik dengan versi LAMA (bukan terakhir) -> tetap versi baru
    r4 = _simpan(client, draft.id, SUDAH_1)
    assert r4.status_code == 201 and r4.json()["nomor_versi"] == 3

    # dict kosong diperbolehkan (analis menghapus semua tanggapan)
    r5 = _simpan(client, draft.id, {})
    assert r5.status_code == 201, r5.text
    assert r5.json()["nomor_versi"] == 4 and r5.json()["jumlah_pasal"] == 0 and r5.json()["sudah"] == {}
    assert _simpan(client, draft.id, {}).json()["baru"] is False


def test_v02_nomor_versi_terpisah_per_profil_dan_dokumen(client: TestClient, db_session: Session):
    draft_a = _dok(db_session)
    draft_b = _dok(db_session, "RANCANGAN SEOJK REKAAN LAIN")

    assert _simpan(client, draft_a.id, SUDAH_1).json()["nomor_versi"] == 1
    assert _simpan(client, draft_a.id, SUDAH_2).json()["nomor_versi"] == 2
    # profil lain pada dokumen yang sama mulai dari 1, walau isinya identik dengan versi profil pertama
    r = _simpan(client, draft_a.id, SUDAH_2, profil="unit_hukum")
    assert r.status_code == 201 and r.json()["nomor_versi"] == 1 and r.json()["profil"] == "unit_hukum"
    # dokumen lain mulai dari 1
    r = _simpan(client, draft_b.id, SUDAH_2)
    assert r.status_code == 201 and r.json()["nomor_versi"] == 1
    # profil dibersihkan (strip) sebelum disimpan
    r = _simpan(client, draft_b.id, SUDAH_1, profil=f"  {PROFIL}  ")
    assert r.status_code == 201 and r.json()["profil"] == PROFIL and r.json()["nomor_versi"] == 2

    assert _jumlah_versi(db_session, draft_a.id, PROFIL) == 2
    assert _jumlah_versi(db_session, draft_a.id, "unit_hukum") == 1
    assert _jumlah_versi(db_session, draft_b.id, PROFIL) == 2


def test_v03_simpan_tidak_memanggil_ml(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(draft.id, tercatat)
    assert _simpan(client, draft.id, SUDAH_1).status_code == 201
    assert client.get(_url(draft.id, f"?profil={PROFIL}")).status_code == 200
    assert client.get(_url(draft.id, f"/1?profil={PROFIL}")).status_code == 200
    assert tercatat == []


def test_v04_balapan_dua_simpan_bersamaan_nomor_tidak_bertabrakan(client: TestClient, db_session: Session):
    """Sesi A memegang kunci baris dokumen; simpan sesi B menunggu lalu memakai nomor berikutnya."""
    from tests.conftest import TestingSessionLocal

    draft = _dok(db_session)
    sesi_a, sesi_b = TestingSessionLocal(), TestingSessionLocal()
    hasil_b: dict[str, Any] = {}
    try:
        terakhir = tanggapan_versi_service._nomor_terakhir_terkunci(sesi_a, draft.id, PROFIL)
        assert terakhir is None

        def simpan_b() -> None:
            versi, baru = tanggapan_versi_service.simpan_versi(sesi_b, draft.id, PROFIL, SUDAH_2, None, None)
            hasil_b.update(nomor=versi.nomor_versi, baru=baru)

        t = threading.Thread(target=simpan_b)
        t.start()
        time.sleep(0.5)
        assert t.is_alive(), "simpan B harus menunggu kunci baris dokumen milik sesi A"

        sesi_a.add(DraftTanggapanVersi(document_id=draft.id, profil=PROFIL, nomor_versi=1, sudah=SUDAH_1))
        sesi_a.commit()
        t.join(timeout=10)
        assert not t.is_alive()
    finally:
        sesi_a.close()
        sesi_b.close()

    assert hasil_b == {"nomor": 2, "baru": True}
    assert _jumlah_versi(db_session, draft.id, PROFIL) == 2


# ---------------------------------------------------------------------------
# Daftar & detail
# ---------------------------------------------------------------------------

def test_v05_daftar_terbaru_dulu_tanpa_sudah(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    _simpan(client, draft.id, SUDAH_1, catatan_versi="Versi satu")
    _simpan(client, draft.id, SUDAH_2)
    _simpan(client, draft.id, {"Pasal 1": "a", "Pasal 2": "b", "Pasal 3": "c"}, catatan_versi="Versi tiga")
    _simpan(client, draft.id, SUDAH_1, profil="unit_hukum")

    resp = client.get(_url(draft.id, f"?profil={PROFIL}"))
    assert resp.status_code == 200, resp.text
    daftar = resp.json()
    assert [v["nomor_versi"] for v in daftar] == [3, 2, 1]
    assert [v["jumlah_pasal"] for v in daftar] == [3, 2, 1]
    assert [v["catatan_versi"] for v in daftar] == ["Versi tiga", None, "Versi satu"]
    for v in daftar:
        assert "sudah" not in v
        assert set(v) == {"nomor_versi", "profil", "catatan_versi", "jumlah_pasal", "dibuat_oleh", "created_at"}
        assert v["profil"] == PROFIL
        assert v["dibuat_oleh"] is None  # auth mati

    assert [v["nomor_versi"] for v in client.get(_url(draft.id, "?profil=unit_hukum")).json()] == [1]
    assert client.get(_url(draft.id, "?profil=profil_tanpa_versi")).json() == []
    # profil query dibersihkan (strip)
    assert len(client.get(_url(draft.id, f"?profil=%20{PROFIL}%20")).json()) == 3


def test_v06_dibuat_oleh_saat_auth_aktif_dan_izin(client: TestClient, db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    draft = _dok(db_session)
    analis = _pengguna(db_session, PeranPengguna.analis, nama="Analis Rekaan Satu")
    analis_tanpa_nama = _pengguna(db_session, PeranPengguna.analis)
    pilot = _pengguna(db_session, PeranPengguna.pilot_user)

    # tanpa izin ANALISA_JALANKAN -> 403; tanpa token -> 401
    assert client.post(_url(draft.id), json={"profil": PROFIL, "sudah": SUDAH_1}, headers=_token(pilot)).status_code == 403
    assert client.get(_url(draft.id, f"?profil={PROFIL}"), headers=_token(pilot)).status_code == 403
    assert client.get(_url(draft.id, f"/1?profil={PROFIL}"), headers=_token(pilot)).status_code == 403
    assert client.post(_url(draft.id), json={"profil": PROFIL, "sudah": SUDAH_1}).status_code == 401
    assert _jumlah_versi(db_session, draft.id) == 0

    r = client.post(_url(draft.id), json={"profil": PROFIL, "sudah": SUDAH_1}, headers=_token(analis))
    assert r.status_code == 201, r.text
    assert r.json()["dibuat_oleh"] == {"id": analis.id, "nama": "Analis Rekaan Satu"}
    r = client.post(_url(draft.id), json={"profil": PROFIL, "sudah": SUDAH_2}, headers=_token(analis_tanpa_nama))
    assert r.json()["dibuat_oleh"] == {"id": analis_tanpa_nama.id, "nama": analis_tanpa_nama.username}

    daftar = client.get(_url(draft.id, f"?profil={PROFIL}"), headers=_token(analis)).json()
    assert [v["dibuat_oleh"] for v in daftar] == [
        {"id": analis_tanpa_nama.id, "nama": analis_tanpa_nama.username},
        {"id": analis.id, "nama": "Analis Rekaan Satu"},
    ]
    detail = client.get(_url(draft.id, f"/1?profil={PROFIL}"), headers=_token(analis)).json()
    assert detail["dibuat_oleh"] == {"id": analis.id, "nama": "Analis Rekaan Satu"}

    audit = _audit(db_session, SIMPAN_VERSI_TANGGAPAN, draft.id)
    assert [a.user_id for a in audit] == [analis.id, analis_tanpa_nama.id]


def test_v07_detail_utuh_dan_404(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    sudah_panjang = {
        "Pasal 5": "Baris pertama rekaan.\nBaris kedua dengan tanda kutip \"ganda\" dan simbol § ±.",
        "Pasal 9 ayat (2)": "x" * 4000,
    }
    _simpan(client, draft.id, SUDAH_1)
    _simpan(client, draft.id, sudah_panjang, catatan_versi="Versi lengkap")

    resp = client.get(_url(draft.id, f"/2?profil={PROFIL}"))
    assert resp.status_code == 200, resp.text
    b = resp.json()
    assert b["sudah"] == sudah_panjang
    assert b["nomor_versi"] == 2 and b["jumlah_pasal"] == 2 and b["catatan_versi"] == "Versi lengkap"
    assert "baru" not in b
    assert client.get(_url(draft.id, f"/1?profil={PROFIL}")).json()["sudah"] == SUDAH_1

    for akhiran in (f"/3?profil={PROFIL}", "/1?profil=unit_hukum"):
        r = client.get(_url(draft.id, akhiran))
        assert r.status_code == 404, akhiran
        assert r.json()["detail"]["code"] == "versi_tidak_ditemukan"
        assert r.json()["detail"]["message"] == "Versi draft tanggapan tidak ditemukan."
    # versi dokumen lain tidak dapat dibaca lewat dokumen ini
    draft_lain = _dok(db_session, "RANCANGAN REKAAN LAIN V07")
    assert client.get(_url(draft_lain.id, f"/1?profil={PROFIL}")).status_code == 404


# ---------------------------------------------------------------------------
# Validasi & akses
# ---------------------------------------------------------------------------

def test_v08_bukan_draft_422(client: TestClient, db_session: Session):
    korpus = _dok(db_session, "POJK Rekaan Korpus V08", peran=PeranDokumen.corpus_eksisting)
    for resp in (
        _simpan(client, korpus.id, SUDAH_1),
        client.get(_url(korpus.id, f"?profil={PROFIL}")),
        client.get(_url(korpus.id, f"/1?profil={PROFIL}")),
    ):
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "bukan_draft"
    assert _jumlah_versi(db_session, korpus.id) == 0
    assert _audit(db_session, SIMPAN_VERSI_TANGGAPAN, korpus.id) == []


def test_v09_batas_isian_422(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    kasus_sudah = [
        {f"Pasal {i}": "t" for i in range(301)},
        {"P" * 41: "teks"},
        {"Pasal 5": "x" * 4001},
    ]
    for sudah in kasus_sudah:
        r = _simpan(client, draft.id, sudah)
        assert r.status_code == 422
        assert r.json()["detail"]["code"] == "sudah_tidak_valid"

    for body in (
        {"profil": "", "sudah": SUDAH_1},
        {"profil": "   ", "sudah": SUDAH_1},
        {"profil": "a" * 65, "sudah": SUDAH_1},
        {"profil": "unit\x00it", "sudah": SUDAH_1},
        {"sudah": SUDAH_1},
        {"profil": PROFIL},
        {"profil": PROFIL, "sudah": {"Pasal 5": 7}},
        {"profil": PROFIL, "sudah": SUDAH_1, "catatan_versi": "c" * 501},
    ):
        assert client.post(_url(draft.id), json=body).status_code == 422, body
    assert _jumlah_versi(db_session, draft.id) == 0

    # catatan_versi: karakter kontrol dibuang, tepat 500 karakter diterima, isi spasi saja menjadi null
    r = _simpan(client, draft.id, SUDAH_1, catatan_versi="Catatan\x00\x07 rekaan " + "c" * 484)
    assert r.status_code == 201, r.text
    assert r.json()["catatan_versi"] == "Catatan rekaan " + "c" * 484
    assert len(r.json()["catatan_versi"]) == 499
    r = _simpan(client, draft.id, SUDAH_2, catatan_versi="c" * 500)
    assert r.status_code == 201
    r = _simpan(client, draft.id, {"Pasal 1": "baru"}, catatan_versi="   ")
    assert r.status_code == 201 and r.json()["catatan_versi"] is None

    # profil query wajib pada GET
    assert client.get(_url(draft.id)).status_code == 422
    assert client.get(_url(draft.id, "/1")).status_code == 422
    r = client.get(_url(draft.id, "?profil=%20%20"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "profil_wajib"
    r = client.get(_url(draft.id, "/1?profil="))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "profil_wajib"
    assert client.get(_url(draft.id, f"?profil={'a' * 65}")).status_code == 422


def test_v10_akses_dokumen(client: TestClient, db_session: Session):
    # korpus non-publik saat auth mati + proteksi aktif -> 403 dari check_document_access (sebelum bukan_draft)
    rahasia = _dok(db_session, "POJK Rekaan Non-publik V10", peran=PeranDokumen.corpus_eksisting,
                   akses=KlasifikasiAkses.non_publik)
    for resp in (
        _simpan(client, rahasia.id, SUDAH_1),
        client.get(_url(rahasia.id, f"?profil={PROFIL}")),
        client.get(_url(rahasia.id, f"/1?profil={PROFIL}")),
    ):
        assert resp.status_code == 403
    # draft kajian tidak dikenai pembatasan klasifikasi (check_non_public_access)
    draft_np = _dok(db_session, akses=KlasifikasiAkses.non_publik)
    assert _simpan(client, draft_np.id, SUDAH_1).status_code == 201
    # dokumen nonaktif / tidak ada -> 404
    nonaktif = _dok(db_session, aktif=False)
    r = _simpan(client, nonaktif.id, SUDAH_1)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "dokumen_nonaktif"
    assert client.get(_url(nonaktif.id, f"?profil={PROFIL}")).status_code == 404
    assert _simpan(client, 999999, SUDAH_1).status_code == 404
    assert client.get(_url(999999, f"/1?profil={PROFIL}")).status_code == 404


# ---------------------------------------------------------------------------
# Ekspor dengan versi
# ---------------------------------------------------------------------------

def _url_ekspor(document_id: int, query: str = "") -> str:
    return f"/api/v1/ml/tanggapan/{document_id}/ekspor{query}"


def test_v11_ekspor_memakai_sudah_versi_tersimpan(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    _simpan(client, draft.id, SUDAH_1)
    _simpan(client, draft.id, SUDAH_2)
    tercatat: list[httpx.Request] = []
    _pasang_ml(draft.id, tercatat)

    resp = client.post(_url_ekspor(draft.id, f"?profil={PROFIL}&versi=1"), json={"format": "pdf"})
    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"%PDF-")
    assert len(tercatat) == 1
    assert tercatat[0].url.params.get("profil") == PROFIL
    assert json.loads(tercatat[0].content) == SUDAH_1

    # body `sudah` kosong ({}) bersama versi diperbolehkan; tanpa body juga
    resp = client.post(_url_ekspor(draft.id, f"?profil={PROFIL}&versi=2"), json={"sudah": {}})
    assert resp.status_code == 200, resp.text
    assert json.loads(tercatat[1].content) == SUDAH_2
    assert client.post(_url_ekspor(draft.id, f"?profil={PROFIL}&versi=2")).status_code == 200
    assert json.loads(tercatat[2].content) == SUDAH_2

    audit = _audit(db_session, EXPORT_TANGGAPAN_POV, draft.id)
    assert [a.detail.get("versi") for a in audit] == [1, 2, 2]
    assert audit[0].detail == {
        "document_id": draft.id,
        "profil": PROFIL,
        "format": "pdf",
        "harmonisasi_disaring": False,
        "jumlah_pasal": 1,
        "versi": 1,
    }

    # tanpa versi: perilaku lama (body `sudah` diteruskan; audit tanpa kunci versi)
    resp = client.post(_url_ekspor(draft.id, f"?profil={PROFIL}"), json={"sudah": {"Pasal 7": "langsung"}})
    assert resp.status_code == 200
    assert json.loads(tercatat[3].content) == {"Pasal 7": "langsung"}
    assert "versi" not in _audit(db_session, EXPORT_TANGGAPAN_POV, draft.id)[-1].detail


def test_v12_ekspor_versi_galat(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    _simpan(client, draft.id, SUDAH_1)
    tercatat: list[httpx.Request] = []
    _pasang_ml(draft.id, tercatat)

    r = client.post(_url_ekspor(draft.id, f"?profil={PROFIL}&versi=1"), json={"sudah": {"Pasal 5": "isian body"}})
    assert r.status_code == 422
    assert r.json()["detail"] == {
        "code": "versi_dan_sudah",
        "message": "Pilih salah satu: versi tersimpan atau isian sudah.",
    }
    for query in ("?versi=1", "?profil=%20&versi=1"):
        r = client.post(_url_ekspor(draft.id, query))
        assert r.status_code == 422, query
        assert r.json()["detail"]["code"] == "profil_wajib"
    for query in (f"?profil={PROFIL}&versi=2", "?profil=unit_hukum&versi=1"):
        r = client.post(_url_ekspor(draft.id, query))
        assert r.status_code == 404, query
        assert r.json()["detail"]["code"] == "versi_tidak_ditemukan"
    assert client.post(_url_ekspor(draft.id, f"?profil={PROFIL}&versi=0")).status_code == 422

    korpus = _dok(db_session, "POJK Rekaan Korpus V12", peran=PeranDokumen.corpus_eksisting)
    r = client.post(_url_ekspor(korpus.id, f"?profil={PROFIL}&versi=1"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bukan_draft"

    assert tercatat == []
    assert _audit(db_session, EXPORT_TANGGAPAN_POV, draft.id) == []


# ---------------------------------------------------------------------------
# Audit & CASCADE
# ---------------------------------------------------------------------------

def test_v13_audit_simpan_tanpa_teks(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    teks_rahasia = "Teks tanggapan analis rekaan yang tidak boleh masuk audit."
    catatan_rahasia = "Catatan versi rekaan yang tidak boleh masuk audit."
    sudah = {"Pasal 5": teks_rahasia, "Pasal 9": "lainnya"}

    assert _simpan(client, draft.id, sudah, catatan_versi=catatan_rahasia).status_code == 201
    assert _simpan(client, draft.id, sudah).status_code == 200

    audit = _audit(db_session, SIMPAN_VERSI_TANGGAPAN, draft.id)
    assert [a.detail for a in audit] == [
        {"document_id": draft.id, "profil": PROFIL, "nomor_versi": 1, "jumlah_pasal": 2, "baru": True},
        {"document_id": draft.id, "profil": PROFIL, "nomor_versi": 1, "jumlah_pasal": 2, "baru": False},
    ]
    isi = json.dumps([a.detail for a in audit], ensure_ascii=False)
    for rahasia in (teks_rahasia, catatan_rahasia, "Pasal 5", "lainnya"):
        assert rahasia not in isi
    assert audit[0].user_id is None


def test_v14_dokumen_dihapus_versi_ikut_terhapus(client: TestClient, db_session: Session):
    draft = _dok(db_session)
    draft_lain = _dok(db_session, "RANCANGAN REKAAN LAIN V14")
    _simpan(client, draft.id, SUDAH_1)
    _simpan(client, draft.id, SUDAH_2)
    _simpan(client, draft_lain.id, SUDAH_1)
    assert _jumlah_versi(db_session, draft.id) == 2

    db_session.execute(delete(Document).where(Document.id == draft.id))
    db_session.commit()

    assert _jumlah_versi(db_session, draft.id) == 0
    assert _jumlah_versi(db_session, draft_lain.id) == 1


def test_v15_pengguna_dihapus_dibuat_oleh_null(client: TestClient, db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    draft = _dok(db_session)
    analis = _pengguna(db_session, PeranPengguna.analis, nama="Analis Rekaan Dihapus")
    assert client.post(_url(draft.id), json={"profil": PROFIL, "sudah": SUDAH_1}, headers=_token(analis)).status_code == 201

    db_session.execute(delete(AuditLog).where(AuditLog.user_id == analis.id))
    db_session.execute(delete(User).where(User.id == analis.id))
    db_session.commit()

    monkeypatch.setattr(settings, "auth_enabled", False)
    assert client.get(_url(draft.id, f"?profil={PROFIL}")).json()[0]["dibuat_oleh"] is None
    assert client.get(_url(draft.id, f"/1?profil={PROFIL}")).json()["dibuat_oleh"] is None
