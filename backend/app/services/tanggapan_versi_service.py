"""
app/services/tanggapan_versi_service.py
Riwayat versi draft tanggapan PoV (#80, US-56) — opsi A: yang disimpan hanya tanggapan analis per pasal
(`sudah`); surat/ekspor selalu disusun ulang oleh layanan analisa dari `sudah`.

Riwayat bersifat tambah-saja: tidak ada fungsi ubah/hapus versi.
"""
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.draft_tanggapan_versi import DraftTanggapanVersi
from app.models.user import User


def normalisasi_sudah(sudah: dict[str, str]) -> list[tuple[str, str]]:
    """
    Bentuk pembanding dua isian `sudah`: pasangan (kunci, nilai) setelah strip, terurut.
    Berupa daftar (bukan dict) agar dua kunci yang sama setelah strip tidak saling menimpa.
    """
    return sorted((str(k).strip(), str(v).strip()) for k, v in sudah.items())


def _nomor_terakhir_terkunci(db: Session, document_id: int, profil: str) -> Optional[DraftTanggapanVersi]:
    """
    Kunci baris dokumen (SELECT ... FOR NO KEY UPDATE) lalu ambil versi terakhir (document_id, profil).
    Dua penyimpanan bersamaan untuk dokumen yang sama menunggu bergiliran sampai transaksi pertama selesai,
    sehingga nomor versi tidak bertabrakan. FOR NO KEY UPDATE (bukan FOR UPDATE) agar insert baris lain yang
    merujuk documents (FK, kunci KEY SHARE) tidak ikut tertahan.
    """
    db.query(Document.id).filter(Document.id == document_id).with_for_update(key_share=True).one()
    return (
        db.query(DraftTanggapanVersi)
        .filter(DraftTanggapanVersi.document_id == document_id, DraftTanggapanVersi.profil == profil)
        .order_by(DraftTanggapanVersi.nomor_versi.desc())
        .first()
    )


def simpan_versi(
    db: Session,
    document_id: int,
    profil: str,
    sudah: dict[str, str],
    catatan_versi: Optional[str],
    user_id: Optional[int],
) -> tuple[DraftTanggapanVersi, bool]:
    """
    Simpan `sudah` sebagai versi baru (nomor terakhir + 1). Bila `sudah` identik dengan versi terakhir
    (setelah normalisasi strip kunci/nilai), tidak ada versi baru: mengembalikan versi terakhir dan False.
    """
    try:
        terakhir = _nomor_terakhir_terkunci(db, document_id, profil)
        if terakhir is not None and normalisasi_sudah(terakhir.sudah or {}) == normalisasi_sudah(sudah):
            db.rollback()  # lepaskan kunci baris dokumen
            return terakhir, False

        versi = DraftTanggapanVersi(
            document_id=document_id,
            profil=profil,
            nomor_versi=(terakhir.nomor_versi + 1) if terakhir is not None else 1,
            sudah=dict(sudah),
            catatan_versi=catatan_versi,
            dibuat_oleh=user_id,
        )
        db.add(versi)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(versi)
    return versi, True


def _ekspresi_jumlah_pasal():
    """Jumlah kunci `sudah` dihitung di basis data agar daftar versi tidak memuat isi teks."""
    kunci = func.jsonb_object_keys(DraftTanggapanVersi.sudah).table_valued("kunci")
    return select(func.count()).select_from(kunci).scalar_subquery()


def daftar_versi(db: Session, document_id: int, profil: str) -> list[dict[str, Any]]:
    """Riwayat versi (document_id, profil), terbaru dulu, tanpa isi `sudah`."""
    rows = (
        db.query(
            DraftTanggapanVersi.nomor_versi,
            DraftTanggapanVersi.profil,
            DraftTanggapanVersi.catatan_versi,
            DraftTanggapanVersi.created_at,
            _ekspresi_jumlah_pasal().label("jumlah_pasal"),
            User.id.label("user_id"),
            User.nama_lengkap,
            User.username,
        )
        .outerjoin(User, User.id == DraftTanggapanVersi.dibuat_oleh)
        .filter(DraftTanggapanVersi.document_id == document_id, DraftTanggapanVersi.profil == profil)
        .order_by(DraftTanggapanVersi.nomor_versi.desc())
        .all()
    )
    return [
        {
            "nomor_versi": r.nomor_versi,
            "profil": r.profil,
            "catatan_versi": r.catatan_versi,
            "jumlah_pasal": int(r.jumlah_pasal or 0),
            "dibuat_oleh": _pembuat(r.user_id, r.nama_lengkap, r.username),
            "created_at": r.created_at,
        }
        for r in rows
    ]


def ambil_versi(db: Session, document_id: int, profil: str, nomor_versi: int) -> Optional[DraftTanggapanVersi]:
    return (
        db.query(DraftTanggapanVersi)
        .filter(
            DraftTanggapanVersi.document_id == document_id,
            DraftTanggapanVersi.profil == profil,
            DraftTanggapanVersi.nomor_versi == nomor_versi,
        )
        .first()
    )


def _pembuat(user_id: Optional[int], nama_lengkap: Optional[str], username: Optional[str]) -> Optional[dict[str, Any]]:
    if user_id is None:
        return None
    return {"id": user_id, "nama": (nama_lengkap or "").strip() or username}


def detail_versi(versi: DraftTanggapanVersi) -> dict[str, Any]:
    """Representasi lengkap satu versi (bentuk TanggapanVersiDetail)."""
    sudah = dict(versi.sudah or {})
    user = versi.pembuat if versi.dibuat_oleh is not None else None
    return {
        "nomor_versi": versi.nomor_versi,
        "profil": versi.profil,
        "catatan_versi": versi.catatan_versi,
        "jumlah_pasal": len(sudah),
        "dibuat_oleh": _pembuat(user.id, user.nama_lengkap, user.username) if user is not None else None,
        "created_at": versi.created_at,
        "sudah": sudah,
    }
