"""
Pengujian hak akses per pengguna (Weekly #12, opsi B): users.izin_khusus, izin efektif,
katalog izin, penjaga 409, jejak audit, dan migrasi.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import alembic.command
import alembic.config
import jwt
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.config import settings
from app.core.permissions import (
    HAK_AKSES_PERAN,
    KATALOG_IZIN,
    Izin,
    PeranPengguna,
    boleh_baca_nonpublik,
    izin_efektif,
    izin_yang_kurang,
    punya_izin,
)
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.models.user import User
from app.routers.auth import ALGORITHM
from app.routers.users import update_user
from app.schemas.user import UserUpdateIn
from tests.conftest import TEST_DATABASE_URL, TestingSessionLocal, make_pdf, test_engine

USERS = "/api/v1/users/"
PESAN_SENDIRI = "Anda tidak dapat mencabut hak Kelola pengguna dari akun Anda sendiri."
PESAN_PENGELOLA = "Minimal harus ada satu akun aktif yang memiliki hak Kelola pengguna."


def kode(peran: PeranPengguna) -> list[str]:
    return sorted(i.value for i in HAK_AKSES_PERAN[peran])


@pytest.fixture
def buat(db_session):
    """Membuat akun langsung di DB."""
    def _buat(username, role="analis", izin_khusus=None, is_active=True) -> User:
        user = User(
            username=username, hashed_password="x", role=role, izin_khusus=izin_khusus, is_active=is_active
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user
    return _buat


def h(user: User) -> dict:
    """Header Authorization untuk akun."""
    token = jwt.encode(
        {"sub": user.username, "role": user.role, "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        settings.secret_key,
        algorithm=ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def h_kunci() -> dict:
    return {"X-Internal-API-Key": settings.internal_api_key}


def ubah(client, aktor, target, body):
    headers = h(aktor) if aktor is not None else h_kunci()
    return client.patch(f"{USERS}{target.id}", headers=headers, json=body)


def audit_user(db, target, action="UPDATE_USER") -> list[AuditLog]:
    return (
        db.query(AuditLog)
        .filter(AuditLog.action == action, AuditLog.target_resource == f"user:{target.id}")
        .order_by(AuditLog.id)
        .all()
    )


def pastikan_409(res, code, message=None):
    assert res.status_code == 409, res.text
    detail = res.json()["detail"]
    assert detail["code"] == code
    if message is not None:
        assert detail == {"code": code, "message": message}


# ---------------------------------------------------------------------------
# Bawaan identik & izin efektif
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("peran", list(PeranPengguna))
def test_bawaan_identik_dengan_peran(auth_client, buat, peran):
    user = buat("bawaan", role=peran.value)
    assert izin_efektif(user) == HAK_AKSES_PERAN[peran]

    res = auth_client.get("/api/v1/auth/me", headers=h(user))
    assert res.status_code == 200
    assert res.json() == {
        "auth_enabled": True,
        "username": "bawaan",
        "nama_lengkap": None,
        "unit_kerja": None,
        "role": peran.value,
        "izin": kode(peran),
        "pakai_izin_khusus": False,
    }


def test_izin_khusus_null_disimpan_sebagai_null_sql(db_session, buat):
    buat("nol")
    assert db_session.execute(text("SELECT izin_khusus IS NULL FROM users WHERE username='nol'")).scalar() is True


def test_izin_efektif_nonaktif_dan_peran_tak_dikenal_kosong():
    assert izin_efektif(None) == set()
    for role, aktif in [("admin_sistem", False), ("peran_aneh", True)]:
        for khusus in (None, ["AUDIT_BACA"]):
            assert izin_efektif(SimpleNamespace(role=role, is_active=aktif, izin_khusus=khusus)) == set()


def test_izin_efektif_tidak_membocorkan_himpunan_bawaan():
    user = SimpleNamespace(role="analis", is_active=True, izin_khusus=None)
    izin_efektif(user).clear()
    assert HAK_AKSES_PERAN[PeranPengguna.analis]


def test_auth_me_izin_khusus(auth_client, buat):
    user = buat("khusus", izin_khusus=["KB_BACA", "AUDIT_BACA"])
    data = auth_client.get("/api/v1/auth/me", headers=h(user)).json()
    assert data["izin"] == ["AUDIT_BACA", "KB_BACA"]
    assert data["pakai_izin_khusus"] is True
    assert "izin_khusus" not in data


def test_menambah_izin_audit_untuk_analis(auth_client, buat):
    biasa = buat("analis_biasa")
    khusus = buat("analis_audit", izin_khusus=kode(PeranPengguna.analis) + ["AUDIT_BACA"])
    assert auth_client.get("/api/v1/audit-logs/", headers=h(biasa)).status_code == 403
    assert auth_client.get("/api/v1/audit-logs/", headers=h(khusus)).status_code == 200


def test_mencabut_izin_unggah_analis(auth_client, buat):
    khusus = buat("tanpa_unggah", izin_khusus=[k for k in kode(PeranPengguna.analis) if k != "DOKUMEN_UNGGAH"])
    res = auth_client.post(
        "/api/v1/ingest/upload-pdf",
        headers=h(khusus),
        files={"file": ("a.pdf", make_pdf("isi"), "application/pdf")},
    )
    assert res.status_code == 403
    assert res.json()["detail"] == {
        "code": "akses_ditolak",
        "izin": "DOKUMEN_UNGGAH",
        "peran": "analis",
        "message": "Akun Anda tidak memiliki izin DOKUMEN_UNGGAH untuk aksi ini.",
    }


def test_daftar_kosong_berarti_tanpa_izin(auth_client, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("kosong")
    res = ubah(auth_client, admin, target, {"izin_khusus": []})
    assert res.status_code == 200
    assert res.json()["izin_khusus"] == [] and res.json()["izin_efektif"] == []
    me = auth_client.get("/api/v1/auth/me", headers=h(target)).json()
    assert me["izin"] == [] and me["pakai_izin_khusus"] is True
    assert auth_client.get("/api/v1/categories/", headers=h(target)).status_code == 403


def test_punya_izin_dan_nonpublik_mengikuti_izin_efektif(auth_client, buat):
    tanpa = buat("tanpa", izin_khusus=["KB_BACA"])
    dengan = buat("dengan", role="pilot_user", izin_khusus=["KB_BACA", "KB_BACA_NONPUBLIK", "METADATA_KOREKSI"])
    assert not boleh_baca_nonpublik(tanpa) and boleh_baca_nonpublik(dengan)
    assert not punya_izin(tanpa, Izin.METADATA_KOREKSI) and punya_izin(dengan, Izin.METADATA_KOREKSI)
    assert not punya_izin(tanpa, Izin.DRAFT_PUBLIKASI)


def test_endpoint_dokumen_mengikuti_izin_efektif(auth_client, db_session, test_storage, buat):
    """Teks non-publik dan koreksi metadata (perlu_salah_satu_izin + punya_izin di documents.py)."""
    doc = Document(
        title="Dokumen Non-Publik Izin",
        regulation_number="IZIN-1",
        regulation_type="POJK",
        regulation_year=2026,
        access_classification=KlasifikasiAkses.non_publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        file_path_pdf="kb/izin.pdf",
        file_hash="hash_izin_per_pengguna",
        file_size_bytes=10,
        full_text="Teks rahasia",
        is_active=True,
    )
    db_session.add(doc)
    db_session.commit()
    berkas = test_storage.base_path / "kb" / "izin.pdf"
    berkas.parent.mkdir(parents=True, exist_ok=True)
    berkas.write_bytes(make_pdf("izin per pengguna"))

    tanpa = buat("tanpa_np", izin_khusus=["KB_BACA"])
    dengan = buat("dengan_np", role="pilot_user", izin_khusus=["KB_BACA", "KB_BACA_NONPUBLIK", "METADATA_KOREKSI"])
    publikasi = buat("hanya_publikasi", izin_khusus=["KB_BACA", "DRAFT_PUBLIKASI"])

    res = auth_client.get(f"/api/v1/documents/{doc.id}/text", headers=h(tanpa))
    assert res.status_code == 403
    assert res.json()["detail"] == {"code": "akses_ditolak", "izin": "KB_BACA_NONPUBLIK"}
    assert auth_client.get(f"/api/v1/documents/{doc.id}/text", headers=h(dengan)).status_code == 200

    url = f"/api/v1/documents/{doc.id}/metadata"
    assert auth_client.patch(url, headers=h(tanpa), json={"title": "Baru"}).status_code == 403
    res = auth_client.patch(url, headers=h(publikasi), json={"title": "Baru"})
    assert res.status_code == 403
    assert res.json()["detail"]["izin"] == "METADATA_KOREKSI"
    assert auth_client.patch(url, headers=h(dengan), json={"title": "Baru"}).status_code == 200


# ---------------------------------------------------------------------------
# PATCH / POST
# ---------------------------------------------------------------------------
def test_patch_simpan_reset_dan_tidak_dikirim(auth_client, db_session, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("target")

    res = ubah(auth_client, admin, target, {"izin_khusus": ["KB_BACA", "AUDIT_BACA", "KB_BACA"]})
    assert res.status_code == 200
    assert res.json()["izin_khusus"] == res.json()["izin_efektif"] == ["AUDIT_BACA", "KB_BACA"]

    # Tidak dikirim (termasuk peran yang sama persis) -> tidak berubah
    res = ubah(auth_client, admin, target, {"nama_lengkap": "Nama Baru", "role": "analis"})
    assert res.json()["izin_khusus"] == ["AUDIT_BACA", "KB_BACA"]

    # null -> kembali ke bawaan peran
    res = ubah(auth_client, admin, target, {"izin_khusus": None})
    assert res.json()["izin_khusus"] is None
    assert res.json()["izin_efektif"] == kode(PeranPengguna.analis)


def test_daftar_pengguna_memuat_izin(auth_client, buat):
    admin = buat("adm", role="admin_sistem")
    buat("khusus", izin_khusus=["KB_BACA"])
    data = {u["username"]: u for u in auth_client.get(USERS, headers=h(admin)).json()}
    assert data["adm"]["izin_khusus"] is None
    assert data["adm"]["izin_efektif"] == kode(PeranPengguna.admin_sistem)
    assert data["khusus"]["izin_khusus"] == data["khusus"]["izin_efektif"] == ["KB_BACA"]
    assert "hashed_password" not in data["adm"]


def test_post_dengan_dan_tanpa_izin_khusus(auth_client, db_session, buat):
    admin = buat("adm", role="admin_sistem")
    body = {"username": "baru_khusus", "password": "PasswordAman123!", "role": "pilot_user"}
    res = auth_client.post(USERS, headers=h(admin), json={**body, "izin_khusus": ["KB_BACA", "AUDIT_BACA", "KB_BACA"]})
    assert res.status_code == 201
    assert res.json()["izin_khusus"] == ["AUDIT_BACA", "KB_BACA"]
    [log] = audit_user(db_session, SimpleNamespace(id=res.json()["id"]), "CREATE_USER")
    assert log.detail["izin_khusus_sebelum"] is None
    assert log.detail["izin_khusus_sesudah"] == ["AUDIT_BACA", "KB_BACA"]
    assert log.detail["izin_efektif_sebelum"] == []
    assert log.detail["izin_efektif_sesudah"] == ["AUDIT_BACA", "KB_BACA"]

    res = auth_client.post(USERS, headers=h(admin), json={**body, "username": "baru_biasa"})
    assert res.status_code == 201
    assert res.json()["izin_khusus"] is None
    assert res.json()["izin_efektif"] == kode(PeranPengguna.pilot_user)


def test_kode_tak_dikenal_ditolak_422(auth_client, db_session, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("target")
    assert ubah(auth_client, admin, target, {"izin_khusus": ["KB_BACA", "BUKAN_IZIN"]}).status_code == 422
    db_session.refresh(target)
    assert target.izin_khusus is None
    assert audit_user(db_session, target) == []


@pytest.mark.parametrize("tersimpan, efektif", [
    (["KB_BACA", "IZIN_LAMA", 7, None, {"a": 1}], ["KB_BACA"]),
    ({"KB_BACA": True}, []),
])
def test_data_tersimpan_tak_dikenal_tidak_membuat_500(auth_client, buat, caplog, tersimpan, efektif):
    admin, target = buat("adm", role="admin_sistem"), buat("target_rahasia", izin_khusus=tersimpan)
    with caplog.at_level(logging.WARNING, logger="hero"):
        me = auth_client.get("/api/v1/auth/me", headers=h(target))
    assert me.status_code == 200
    assert me.json()["izin"] == efektif
    pesan = [r.getMessage() for r in caplog.records if "[Izin]" in r.getMessage()]
    assert pesan and all("target_rahasia" not in p for p in pesan)

    daftar = auth_client.get(USERS, headers=h(admin))
    assert daftar.status_code == 200
    assert next(u for u in daftar.json() if u["username"] == "target_rahasia")["izin_khusus"] == efektif


# ---------------------------------------------------------------------------
# Ganti peran mengembalikan izin khusus ke bawaan
# ---------------------------------------------------------------------------
def test_ganti_peran_mereset_izin_khusus(auth_client, db_session, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("target", izin_khusus=["KB_BACA"])
    res = ubah(auth_client, admin, target, {"role": "admin_kb"})
    assert res.status_code == 200
    assert res.json()["izin_khusus"] is None
    assert res.json()["izin_efektif"] == kode(PeranPengguna.admin_kb)
    [log] = audit_user(db_session, target)
    assert log.detail == {
        "role_sebelum": "analis",
        "role_sesudah": "admin_kb",
        "izin_khusus_sebelum": ["KB_BACA"],
        "izin_khusus_sesudah": None,
        "izin_efektif_sebelum": ["KB_BACA"],
        "izin_efektif_sesudah": kode(PeranPengguna.admin_kb),
    }


@pytest.mark.parametrize("dikirim", [["AUDIT_BACA"], [], None])
def test_peran_dan_izin_khusus_sekaligus_memakai_nilai_dikirim(auth_client, buat, dikirim):
    admin, target = buat("adm", role="admin_sistem"), buat("target", izin_khusus=["KB_BACA"])
    res = ubah(auth_client, admin, target, {"role": "admin_kb", "izin_khusus": dikirim})
    assert res.status_code == 200
    assert res.json()["role"] == "admin_kb"
    assert res.json()["izin_khusus"] == dikirim


# ---------------------------------------------------------------------------
# Penjaga 409
# ---------------------------------------------------------------------------
def test_cabut_izin_sendiri(auth_client, db_session, buat):
    admin = buat("adm", role="admin_sistem")
    buat("adm2", role="admin_sistem")
    for izin in ([], ["AUDIT_BACA"]):
        pastikan_409(ubah(auth_client, admin, admin, {"izin_khusus": izin}), "cabut_izin_sendiri", PESAN_SENDIRI)
    db_session.refresh(admin)
    assert admin.izin_khusus is None
    assert audit_user(db_session, admin) == []


def test_izin_lain_milik_sendiri_boleh_diubah(auth_client, buat):
    admin = buat("adm", role="admin_sistem")
    res = ubah(auth_client, admin, admin, {"izin_khusus": ["PENGGUNA_KELOLA", "KB_BACA"]})
    assert res.status_code == 200
    assert res.json()["izin_efektif"] == ["KB_BACA", "PENGGUNA_KELOLA"]


@pytest.mark.parametrize("body", [{"izin_khusus": None}, {"role": "admin_kb"}])
def test_pengelola_non_admin_tidak_bisa_mencabut_haknya_sendiri(auth_client, buat, body):
    """Analis pengelola: reset atau ganti peran sendiri ikut menghapus hak Kelola pengguna."""
    buat("adm", role="admin_sistem")
    analis = buat("analis_kelola", izin_khusus=["PENGGUNA_KELOLA"])
    pastikan_409(ubah(auth_client, analis, analis, body), "cabut_izin_sendiri", PESAN_SENDIRI)


def test_kode_lama_tetap_dipakai(auth_client, buat):
    admin = buat("adm", role="admin_sistem")
    for body in ({"is_active": False}, {"role": "analis"}, {"role": "analis", "izin_khusus": []}):
        pastikan_409(
            ubah(auth_client, admin, admin, body),
            "ubah_diri_sendiri",
            "Admin Sistem tidak dapat menonaktifkan atau menurunkan peran akun sendiri.",
        )


@pytest.mark.parametrize("body", [{"is_active": False}, {"role": "analis"}])
def test_admin_terakhir_didahulukan_dari_pengelola_terakhir(client, buat, body):
    admin = buat("adm", role="admin_sistem")
    pastikan_409(
        ubah(client, None, admin, body),
        "admin_terakhir",
        "Tidak dapat menonaktifkan atau mengubah peran Admin Sistem aktif terakhir.",
    )


def test_admin_terakhir_tetap_berlaku_walau_ada_pengelola_lain(auth_client, buat):
    admin = buat("adm", role="admin_sistem")
    analis = buat("analis_kelola", izin_khusus=["PENGGUNA_KELOLA"])
    pastikan_409(ubah(auth_client, analis, admin, {"is_active": False}), "admin_terakhir")
    assert ubah(auth_client, analis, admin, {"izin_khusus": []}).status_code == 200


@pytest.mark.parametrize("body", [{"izin_khusus": []}, {"is_active": False}, {"role": "analis"}])
def test_pengelola_terakhir_admin_tanpa_hak_kelola_tidak_dihitung(client, db_session, buat, body):
    """AUTH_ENABLED=false: penjaga tetap berlaku; admin yang haknya dicabut atau nonaktif tidak dihitung."""
    admin = buat("adm", role="admin_sistem")
    buat("adm_dicabut", role="admin_sistem", izin_khusus=["AUDIT_BACA"])
    buat("kelola_nonaktif", izin_khusus=["PENGGUNA_KELOLA"], is_active=False)
    pastikan_409(ubah(client, None, admin, body), "pengelola_terakhir", PESAN_PENGELOLA)
    db_session.refresh(admin)
    assert admin.is_active and admin.role == "admin_sistem" and admin.izin_khusus is None
    assert audit_user(db_session, admin) == []


@pytest.mark.parametrize("body", [{"izin_khusus": None}, {"role": "admin_kb"}, {"is_active": False}])
def test_pengelola_terakhir_non_admin(client, buat, body):
    """Termasuk reset izin khusus akibat ganti peran."""
    buat("adm_dicabut", role="admin_sistem", izin_khusus=[])
    analis = buat("analis_kelola", izin_khusus=["PENGGUNA_KELOLA"])
    pastikan_409(ubah(client, None, analis, body), "pengelola_terakhir", PESAN_PENGELOLA)


def test_auth_mati_boleh_mencabut_bila_ada_pengelola_lain(client, buat):
    admin = buat("adm", role="admin_sistem")
    buat("analis_kelola", izin_khusus=["PENGGUNA_KELOLA"])
    assert ubah(client, None, admin, {"izin_khusus": []}).status_code == 200


def test_dua_pencabutan_bersamaan_menyisakan_satu_pengelola(db_session, buat):
    ids = [buat(f"adm_{i}", role="admin_sistem").id for i in range(2)]

    def cabut(user_id):
        with TestingSessionLocal() as db:
            try:
                update_user(user_id, UserUpdateIn(izin_khusus=[]), SimpleNamespace(client=None), db, None)
                return "ok"
            except HTTPException as exc:
                return exc.detail["code"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(cabut, ids)) == ["ok", "pengelola_terakhir"]


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------
def test_audit_izin_khusus_sebelum_sesudah(auth_client, db_session, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("target")
    ubah(auth_client, admin, target, {"izin_khusus": ["KB_BACA", "AUDIT_BACA"]})
    [log] = audit_user(db_session, target)
    assert log.user_id == admin.id
    assert log.detail == {
        "izin_khusus_sebelum": None,
        "izin_khusus_sesudah": ["AUDIT_BACA", "KB_BACA"],
        "izin_efektif_sebelum": kode(PeranPengguna.analis),
        "izin_efektif_sesudah": ["AUDIT_BACA", "KB_BACA"],
    }


def test_tidak_ada_audit_bila_tidak_berubah(auth_client, db_session, buat):
    admin = buat("adm", role="admin_sistem")
    biasa, khusus = buat("biasa"), buat("khusus", izin_khusus=["AUDIT_BACA", "KB_BACA"])
    assert ubah(auth_client, admin, biasa, {"izin_khusus": None, "role": "analis"}).status_code == 200
    assert ubah(auth_client, admin, khusus, {"izin_khusus": ["KB_BACA", "AUDIT_BACA"]}).status_code == 200
    assert audit_user(db_session, biasa) == audit_user(db_session, khusus) == []


def test_perubahan_hak_batal_bila_audit_gagal(auth_client, db_session, buat, monkeypatch):
    """Hak akses tidak pernah berubah tanpa jejak audit."""
    admin, target = buat("adm", role="admin_sistem"), buat("target")

    def gagal(*_a, **_k):
        raise RuntimeError("audit gagal")

    monkeypatch.setattr("app.routers.users.record_audit", gagal)
    with pytest.raises(RuntimeError):
        ubah(auth_client, admin, target, {"izin_khusus": []})
    db_session.rollback()
    db_session.refresh(target)
    assert target.izin_khusus is None


# ---------------------------------------------------------------------------
# Katalog & prasyarat izin
# ---------------------------------------------------------------------------
def test_katalog_memuat_tepat_semua_izin():
    assert len(KATALOG_IZIN) == 15
    assert {e["kode"] for e in KATALOG_IZIN} == {i.value for i in Izin}
    for entri in KATALOG_IZIN:
        assert set(entri) == {"kode", "label", "kelompok", "keterangan", "butuh"}
        assert entri["label"] and entri["kelompok"] and entri["keterangan"]


def test_katalog_butuh():
    butuh = {e["kode"]: e["butuh"] for e in KATALOG_IZIN if e["butuh"]}
    assert butuh == {
        "KB_BACA_NONPUBLIK": ["KB_BACA"],
        "KB_KELOLA": ["KB_BACA"],
        "STATUS_UBAH": ["KB_BACA"],
        "DRAFT_PUBLIKASI": ["KB_BACA"],
        "METADATA_KOREKSI": ["KB_BACA"],
        "ANALISA_EKSPOR": ["ANALISA_JALANKAN"],
    }


@pytest.mark.parametrize("peran", list(PeranPengguna))
def test_bawaan_peran_memenuhi_butuh(peran):
    assert izin_yang_kurang(HAK_AKSES_PERAN[peran]) == []


def test_izin_tidak_lengkap_422(auth_client, db_session, buat):
    admin, target = buat("adm", role="admin_sistem"), buat("target")
    harapan = {
        "code": "izin_tidak_lengkap",
        "message": "Izin yang dipilih belum lengkap. Tambahkan juga: Jalankan analisa, Baca Knowledge Base.",
        "kurang": ["ANALISA_JALANKAN", "KB_BACA"],
    }
    izin = ["ANALISA_EKSPOR", "KB_KELOLA", "STATUS_UBAH"]
    res = ubah(auth_client, admin, target, {"izin_khusus": izin})
    assert res.status_code == 422 and res.json()["detail"] == harapan
    res = auth_client.post(
        USERS,
        headers=h(admin),
        json={"username": "tak_lengkap", "password": "PasswordAman123!", "role": "analis", "izin_khusus": izin},
    )
    assert res.status_code == 422 and res.json()["detail"] == harapan
    db_session.refresh(target)
    assert target.izin_khusus is None
    assert db_session.query(User).filter(User.username == "tak_lengkap").count() == 0

    assert ubah(auth_client, admin, target, {"izin_khusus": izin + harapan["kurang"]}).status_code == 200


def test_endpoint_katalog_izin(auth_client, buat):
    admin, analis = buat("adm", role="admin_sistem"), buat("analis_x")
    res = auth_client.get(f"{USERS}katalog-izin", headers=h(admin))
    assert res.status_code == 200
    assert res.json() == {
        "izin": KATALOG_IZIN,
        "bawaan_peran": {p.value: kode(p) for p in PeranPengguna},
    }
    assert auth_client.get(f"{USERS}katalog-izin", headers=h(analis)).status_code == 403
    assert auth_client.get(f"{USERS}katalog-izin").status_code == 401


# ---------------------------------------------------------------------------
# AUTH_ENABLED=false & migrasi
# ---------------------------------------------------------------------------
def test_auth_mati_tetap_terbuka(client, monkeypatch):
    assert client.get("/api/v1/auth/me").json() == {"auth_enabled": False}
    for path in ("categories/", "documents/needs-review", "ingest/failures", "scraping-sources/"):
        assert client.get(f"/api/v1/{path}").status_code == 200, path

    for path in ("users/", "users/katalog-izin", "audit-logs/"):
        res = client.get(f"/api/v1/{path}")
        assert res.status_code == 403 and res.json()["detail"]["code"] == "butuh_login"
        assert client.get(f"/api/v1/{path}", headers=h_kunci()).status_code == 200

    monkeypatch.setattr(settings, "admin_butuh_kunci_saat_auth_mati", False)
    assert client.get("/api/v1/users/katalog-izin").status_code == 200


def test_migrasi_naik_turun_naik(db_session, buat):
    buat("sebelum_migrasi")
    db_session.close()
    cfg = alembic.config.Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)

    def kolom():
        with test_engine.connect() as conn:
            return conn.execute(text(
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name='users' AND column_name='izin_khusus'"
            )).fetchall()

    try:
        alembic.command.downgrade(cfg, "b2c3d4e5f6a7")
        assert kolom() == []
        alembic.command.upgrade(cfg, "c3d4e5f6a7b8")
        assert [tuple(k) for k in kolom()] == [("jsonb", "YES", None)]
        with test_engine.connect() as conn:
            baris = conn.execute(text("SELECT role, is_active, izin_khusus FROM users")).fetchall()
        assert [tuple(b) for b in baris] == [("analis", True, None)]
    finally:
        alembic.command.upgrade(cfg, "head")
