"""
Pengujian field username di GET /audit-logs/ dan teks kosong pada nama_lengkap/unit_kerja pengguna.
"""
import pytest
from sqlalchemy import event

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.user import User

AUDIT = "/api/v1/audit-logs/"
USERS = "/api/v1/users/"


@pytest.fixture
def h():
    return {"X-Internal-API-Key": settings.internal_api_key}


@pytest.fixture
def buat(db_session):
    """Membuat akun langsung di DB."""
    def _buat(username, **kolom) -> User:
        user = User(username=username, hashed_password="x", role="analis", **{"is_active": True, **kolom})
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user
    return _buat


def catat(db, user_id, jumlah=1, action="UJI"):
    db.add_all([AuditLog(user_id=user_id, action=action, target_resource="uji:1") for _ in range(jumlah)])
    db.commit()


def audit_update(db, user) -> list[AuditLog]:
    return (
        db.query(AuditLog)
        .filter(AuditLog.action == "UPDATE_USER", AuditLog.target_resource == f"user:{user.id}")
        .order_by(AuditLog.id)
        .all()
    )


# ---------------------------------------------------------------------------
# username di GET /audit-logs/
# ---------------------------------------------------------------------------
def test_audit_memuat_username(client, db_session, buat, h):
    aktif, nonaktif = buat("budi.aktif"), buat("siti.nonaktif", is_active=False)
    for user_id in (aktif.id, nonaktif.id, None):
        catat(db_session, user_id)

    res = client.get(AUDIT, headers=h)
    assert res.status_code == 200
    assert {e["user_id"]: e["username"] for e in res.json()} == {
        aktif.id: "budi.aktif",
        nonaktif.id: "siti.nonaktif",
        None: None,
    }
    for entri in res.json():
        assert list(entri) == [
            "id", "user_id", "username", "action", "target_resource", "detail", "ip_address", "timestamp",
        ]


def test_audit_username_tanpa_query_per_entri(client, db_session, buat, h):
    akun = [buat(f"akun{i}") for i in range(4)]
    catat(db_session, akun[0].id)

    def hitung_query_users():
        tercatat = []

        def catat_sql(_conn, _cursor, statement, *_args):
            if "FROM users" in statement:
                tercatat.append(statement)

        engine = db_session.get_bind()
        event.listen(engine, "before_cursor_execute", catat_sql)
        try:
            res = client.get(AUDIT, headers=h, params={"limit": 500})
        finally:
            event.remove(engine, "before_cursor_execute", catat_sql)
        return len(tercatat), res.json()

    assert hitung_query_users()[0] == 1

    for user in akun:
        catat(db_session, user.id, jumlah=10)
    jumlah, entri = hitung_query_users()
    assert len(entri) == 41
    assert {e["username"] for e in entri} == {u.username for u in akun}
    assert jumlah == 1


# ---------------------------------------------------------------------------
# Teks kosong pada nama_lengkap dan unit_kerja
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("lama", [None, ""])
@pytest.mark.parametrize("dikirim", ["", "   ", None])
def test_simpan_kosong_pada_akun_kosong_tanpa_audit(client, db_session, buat, h, lama, dikirim):
    """Termasuk baris lama yang terlanjur menyimpan teks kosong."""
    user = buat("tanpa.nama", nama_lengkap=lama, unit_kerja=lama)
    res = client.patch(f"{USERS}{user.id}", headers=h, json={"nama_lengkap": dikirim, "unit_kerja": dikirim})
    assert res.status_code == 200
    assert res.json()["nama_lengkap"] is None
    assert res.json()["unit_kerja"] is None
    assert audit_update(db_session, user) == []


def test_teks_dipangkas_dan_nilai_sama_tanpa_audit(client, db_session, buat, h):
    user = buat("budi")
    res = client.patch(f"{USERS}{user.id}", headers=h, json={"nama_lengkap": "  Budi  "})
    assert res.status_code == 200
    assert res.json()["nama_lengkap"] == "Budi"
    [log] = audit_update(db_session, user)
    assert log.detail == {"nama_lengkap_sebelum": None, "nama_lengkap_sesudah": "Budi"}

    for nama in ("Budi", " Budi "):
        assert client.patch(f"{USERS}{user.id}", headers=h, json={"nama_lengkap": nama}).status_code == 200
    assert len(audit_update(db_session, user)) == 1


@pytest.mark.parametrize("field", ["nama_lengkap", "unit_kerja"])
@pytest.mark.parametrize("dikirim", ["", None])
def test_mengosongkan_teks_tercatat_di_audit(client, db_session, buat, h, field, dikirim):
    user = buat("budi", **{field: "Budi"})
    res = client.patch(f"{USERS}{user.id}", headers=h, json={field: dikirim})
    assert res.status_code == 200
    assert res.json()[field] is None
    [log] = audit_update(db_session, user)
    assert log.detail == {f"{field}_sebelum": "Budi", f"{field}_sesudah": None}


def test_field_tidak_dikirim_tidak_berubah(client, db_session, buat, h):
    user = buat("budi", nama_lengkap="Budi", unit_kerja="Biro Hukum")
    res = client.patch(f"{USERS}{user.id}", headers=h, json={"is_active": False})
    assert res.status_code == 200
    assert res.json()["nama_lengkap"] == "Budi"
    assert res.json()["unit_kerja"] == "Biro Hukum"
    [log] = audit_update(db_session, user)
    assert not any(k.startswith(("nama_lengkap", "unit_kerja")) for k in log.detail)


def test_post_teks_kosong_disimpan_null(client, db_session, h):
    res = client.post(
        USERS,
        headers=h,
        json={
            "username": "baru.kosong",
            "password": "PasswordAman123!",
            "role": "analis",
            "nama_lengkap": "   ",
            "unit_kerja": "",
        },
    )
    assert res.status_code == 201
    user = db_session.query(User).filter(User.username == "baru.kosong").one()
    assert user.nama_lengkap is None
    assert user.unit_kerja is None


def test_batas_panjang_tetap_berlaku(client, buat, h):
    user = buat("budi")
    url = f"{USERS}{user.id}"
    assert client.patch(url, headers=h, json={"nama_lengkap": "a" * 151}).status_code == 422
    assert client.patch(url, headers=h, json={"nama_lengkap": f" {'a' * 150} "}).status_code == 200
