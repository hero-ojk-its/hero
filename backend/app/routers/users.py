"""
app/routers/users.py
Router manajemen pengguna sistem HERO (Langkah 23, US-01 #32; izin per pengguna Langkah 41).
Seluruh endpoint memerlukan izin PENGGUNA_KELOLA.
"""
import logging
from typing import List, Optional

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.core.permissions import (
    HAK_AKSES_PERAN,
    KATALOG_IZIN,
    Izin,
    PeranPengguna,
    hitung_izin,
    izin_efektif,
    izin_khusus_dikenal,
    izin_yang_kurang,
    kode_urut,
    perlu_izin_admin,
)
from app.models.user import User
from app.schemas.user import KatalogIzinResponse, UserCreateIn, UserResponse, UserUpdateIn
from app.services.audit_service import CREATE_USER, UPDATE_USER, record_audit

logger = logging.getLogger("hero")

router = APIRouter(prefix="/api/v1/users", tags=["Users"])

# Kunci advisory PostgreSQL: perubahan hak akses diproses satu per satu supaya dua permintaan
# bersamaan tidak sama-sama lolos penjaga lalu menyisakan nol pengelola.
KUNCI_UBAH_HAK = 41_001


def _ke_respons(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        nama_lengkap=user.nama_lengkap,
        unit_kerja=user.unit_kerja,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        izin_khusus=izin_khusus_dikenal(user),
        izin_efektif=kode_urut(izin_efektif(user)),
    )


def _siapkan_izin_khusus(izin_khusus: Optional[List[Izin]]) -> Optional[List[str]]:
    """Merapikan izin khusus (unik, urut abjad); 422 bila ada izin prasyarat yang belum disertakan."""
    if izin_khusus is None:
        return None
    kurang = izin_yang_kurang(izin_khusus)
    if kurang:
        label = {entri["kode"]: entri["label"] for entri in KATALOG_IZIN}
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "izin_tidak_lengkap",
                "message": "Izin yang dipilih belum lengkap. Tambahkan juga: "
                + ", ".join(label[kode] for kode in kurang) + ".",
                "kurang": kurang,
            },
        )
    return kode_urut(izin_khusus)


def _ada_pengelola_lain(db: Session, user_id: int) -> bool:
    """Apakah ada akun aktif selain user_id yang memiliki PENGGUNA_KELOLA efektif."""
    lainnya = (
        db.query(User)
        .populate_existing()
        .filter(User.id != user_id, User.is_active == True)  # noqa: E712
        .all()
    )
    return any(Izin.PENGGUNA_KELOLA in izin_efektif(u) for u in lainnya)


@router.get(
    "/",
    response_model=List[UserResponse],
    summary="Daftar akun pengguna sistem",
)
def list_users(
    role: Optional[PeranPengguna] = Query(None, description="Filter berdasarkan peran"),
    is_active: Optional[bool] = Query(None, description="Filter status aktif"),
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin_admin(Izin.PENGGUNA_KELOLA)),
) -> List[UserResponse]:
    """
    Mengembalikan daftar seluruh akun pengguna sistem HERO.
    Kata sandi (hash) tidak pernah disertakan dalam respons.
    """
    query = db.query(User)
    if role is not None:
        role_val = role.value if hasattr(role, "value") else str(role)
        query = query.filter(User.role == role_val)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)

    return [_ke_respons(u) for u in query.order_by(User.id.asc()).all()]


@router.get(
    "/katalog-izin",
    response_model=KatalogIzinResponse,
    summary="Katalog izin dan izin bawaan tiap peran",
)
def katalog_izin(
    current_user=Depends(perlu_izin_admin(Izin.PENGGUNA_KELOLA)),
) -> dict:
    """Daftar izin beserta label dan kelompoknya untuk layar centang hak akses, serta izin bawaan tiap peran."""
    return {
        "izin": KATALOG_IZIN,
        "bawaan_peran": {peran.value: kode_urut(izin) for peran, izin in HAK_AKSES_PERAN.items()},
    }


@router.post(
    "/",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Buat akun pengguna baru",
)
def create_user(
    payload: UserCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin_admin(Izin.PENGGUNA_KELOLA)),
) -> UserResponse:
    """
    Membuat akun pengguna baru dengan peran tertentu.
    Password minimal 12 karakter di-hash menggunakan bcrypt.
    izin_khusus opsional: bila tidak dikirim atau null, akun memakai izin bawaan perannya.
    """
    izin_khusus = _siapkan_izin_khusus(payload.izin_khusus)

    # 1. Cek duplikasi username
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "username_terdaftar",
                "message": f"Username '{payload.username}' sudah terdaftar.",
            },
        )

    # 2. Hash password dengan bcrypt (potong 72 bytes sesuai batas bcrypt)
    plain_bytes = payload.password[:72].encode("utf-8")
    hashed_str = bcrypt.hashpw(plain_bytes, bcrypt.gensalt()).decode("utf-8")

    role_val = payload.role.value if hasattr(payload.role, "value") else str(payload.role)

    # 3. Buat user baru
    new_user = User(
        username=payload.username,
        hashed_password=hashed_str,
        role=role_val,
        nama_lengkap=payload.nama_lengkap,
        unit_kerja=payload.unit_kerja,
        izin_khusus=izin_khusus,
        is_active=True,
    )
    db.add(new_user)
    db.flush()

    # 4. Catat jejak audit (tanpa password) dalam transaksi yang sama dengan pembuatan akun
    actor_id = getattr(current_user, "id", None) if current_user else None
    client_ip = request.client.host if request.client else None
    detail_audit = {
        "username": new_user.username,
        "role": new_user.role,
        "nama_lengkap": new_user.nama_lengkap,
        "unit_kerja": new_user.unit_kerja,
        "is_active": new_user.is_active,
    }
    if new_user.izin_khusus is not None:
        detail_audit["izin_khusus_sebelum"] = None
        detail_audit["izin_khusus_sesudah"] = new_user.izin_khusus
        detail_audit["izin_efektif_sebelum"] = []
        detail_audit["izin_efektif_sesudah"] = kode_urut(izin_efektif(new_user))
    record_audit(
        db,
        action=CREATE_USER,
        user_id=actor_id,
        target_resource=f"user:{new_user.id}",
        detail=detail_audit,
        ip_address=client_ip,
        commit=False,
    )
    db.commit()
    db.refresh(new_user)

    return _ke_respons(new_user)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="Perbarui data atau peran akun pengguna",
)
def update_user(
    user_id: int,
    payload: UserUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(perlu_izin_admin(Izin.PENGGUNA_KELOLA)),
) -> UserResponse:
    """
    Memperbarui profil, peran, status aktif, izin khusus, atau password akun pengguna.
    Tidak ada endpoint DELETE — akun cukup dinonaktifkan (is_active=False).

    Aturan perlindungan:
    - 409 'admin_terakhir': Ditolak bila perubahan menyebabkan tidak ada Admin Sistem aktif.
    - 409 'ubah_diri_sendiri': Ditolak bila Admin Sistem menonaktifkan atau menurunkan peran akun sendiri.
    - 409 'cabut_izin_sendiri': Ditolak bila akun sendiri kehilangan hak Kelola pengguna.
    - 409 'pengelola_terakhir': Ditolak bila tidak ada lagi akun aktif dengan hak Kelola pengguna.

    nama_lengkap/unit_kerja: tidak dikirim = tidak berubah; null atau teks kosong = dikosongkan.
    izin_khusus: tidak dikirim = tidak berubah; null = kembali ke bawaan peran; daftar = disimpan.
    Mengganti peran tanpa mengirim izin_khusus mengembalikan akun ke bawaan peran barunya.
    422 'izin_tidak_lengkap': izin prasyarat belum disertakan dalam daftar.
    """
    kirim_izin_khusus = "izin_khusus" in payload.model_fields_set
    izin_khusus_dikirim = _siapkan_izin_khusus(payload.izin_khusus)
    if kirim_izin_khusus or payload.role is not None or payload.is_active is not None:
        db.execute(select(func.pg_advisory_xact_lock(KUNCI_UBAH_HAK)))

    target = db.query(User).populate_existing().filter(User.id == user_id).first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pengguna dengan ID {user_id} tidak ditemukan.",
        )

    actor_id = getattr(current_user, "id", None) if current_user else None
    target_is_admin = target.role == PeranPengguna.admin_sistem.value
    target_is_active = bool(target.is_active)

    new_role_val = payload.role.value if payload.role and hasattr(payload.role, "value") else (str(payload.role) if payload.role else None)
    will_demote_admin = (new_role_val is not None and new_role_val != PeranPengguna.admin_sistem.value)
    will_deactivate = (payload.is_active is False)

    # Guard 2: ubah_diri_sendiri
    # Admin Sistem tidak boleh menonaktifkan atau menurunkan peran akunnya sendiri
    if actor_id is not None and actor_id == target.id:
        if will_deactivate or (target_is_admin and will_demote_admin):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "ubah_diri_sendiri",
                    "message": "Admin Sistem tidak dapat menonaktifkan atau menurunkan peran akun sendiri.",
                },
            )

    # Guard 1: admin_terakhir
    # Jika target adalah Admin Sistem aktif dan akan dinonaktifkan atau diturunkan perannya
    if target_is_admin and target_is_active and (will_deactivate or will_demote_admin):
        other_admins_count = (
            db.query(User)
            .filter(
                User.id != target.id,
                User.role == PeranPengguna.admin_sistem.value,
                User.is_active == True,  # noqa: E712
            )
            .count()
        )
        if other_admins_count == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "admin_terakhir",
                    "message": "Tidak dapat menonaktifkan atau mengubah peran Admin Sistem aktif terakhir.",
                },
            )

    # Penjaga berdasarkan izin efektif setelah perubahan
    izin_khusus_lama = target.izin_khusus
    peran_berubah = new_role_val is not None and target.role != new_role_val
    if kirim_izin_khusus:
        izin_khusus_baru = izin_khusus_dikirim
    elif peran_berubah:
        izin_khusus_baru = None
    else:
        izin_khusus_baru = izin_khusus_lama

    efektif_sebelum = izin_efektif(target)
    efektif_sesudah = hitung_izin(
        new_role_val if new_role_val is not None else target.role,
        izin_khusus_baru,
        target_is_active if payload.is_active is None else payload.is_active,
    )

    if Izin.PENGGUNA_KELOLA in efektif_sebelum and Izin.PENGGUNA_KELOLA not in efektif_sesudah:
        if actor_id is not None and actor_id == target.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "cabut_izin_sendiri",
                    "message": "Anda tidak dapat mencabut hak Kelola pengguna dari akun Anda sendiri.",
                },
            )
        if not _ada_pengelola_lain(db, target.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "pengelola_terakhir",
                    "message": "Minimal harus ada satu akun aktif yang memiliki hak Kelola pengguna.",
                },
            )

    diff_detail = {}

    if izin_khusus_baru != izin_khusus_lama:
        diff_detail["izin_khusus_sebelum"] = izin_khusus_lama
        diff_detail["izin_khusus_sesudah"] = izin_khusus_baru
        target.izin_khusus = izin_khusus_baru

    if diff_detail or peran_berubah or efektif_sebelum != efektif_sesudah:
        diff_detail["izin_efektif_sebelum"] = kode_urut(efektif_sebelum)
        diff_detail["izin_efektif_sesudah"] = kode_urut(efektif_sesudah)

    if peran_berubah:
        diff_detail["role_sebelum"] = target.role
        diff_detail["role_sesudah"] = new_role_val
        target.role = new_role_val

    if payload.is_active is not None and target.is_active != payload.is_active:
        diff_detail["is_active_sebelum"] = target.is_active
        diff_detail["is_active_sesudah"] = payload.is_active
        target.is_active = payload.is_active

    # Teks profil: yang dikirim dipakai, termasuk null (= dikosongkan). Nilai lama "" dianggap kosong juga.
    for field in ("nama_lengkap", "unit_kerja"):
        if field not in payload.model_fields_set:
            continue
        lama = getattr(target, field) or None
        baru = getattr(payload, field)
        if baru != lama:
            diff_detail[f"{field}_sebelum"] = lama
            diff_detail[f"{field}_sesudah"] = baru
        setattr(target, field, baru)

    if payload.password:
        plain_bytes = payload.password[:72].encode("utf-8")
        target.hashed_password = bcrypt.hashpw(plain_bytes, bcrypt.gensalt()).decode("utf-8")
        diff_detail["password_diubah"] = True

    # Catat jejak audit jika ada perubahan, dalam transaksi yang sama dengan perubahannya
    if diff_detail:
        client_ip = request.client.host if request.client else None
        record_audit(
            db,
            action=UPDATE_USER,
            user_id=actor_id,
            target_resource=f"user:{target.id}",
            detail=diff_detail,
            ip_address=client_ip,
            commit=False,
        )

    db.commit()
    db.refresh(target)

    return _ke_respons(target)
