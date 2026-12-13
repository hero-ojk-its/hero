"""
app/core/permissions.py
Matriks hak akses dan dependensi otorisasi (Langkah 23, US-01 #32; izin per pengguna Langkah 41).

Prinsip utama:
- Dict HAK_AKSES_PERAN menentukan izin bawaan tiap peran.
- Akun boleh punya daftar izin sendiri (users.izin_khusus) yang menggantikan bawaan perannya.
- Semua keputusan izin dibaca lewat izin_efektif(user), bukan langsung dari HAK_AKSES_PERAN.
- Router tidak boleh memeriksa nama peran secara langsung.
- Bila AUTH_ENABLED=false, seluruh pemeriksaan otorisasi dilewati (mengembalikan None).
"""
import logging
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set

from fastapi import Depends, HTTPException, status

from app.config import settings

logger = logging.getLogger("hero")


class Izin(str, Enum):
    """Daftar kode hak akses fitur dalam sistem HERO."""
    KB_BACA = "KB_BACA"
    KB_BACA_NONPUBLIK = "KB_BACA_NONPUBLIK"
    DOKUMEN_UNGGAH = "DOKUMEN_UNGGAH"
    METADATA_KOREKSI = "METADATA_KOREKSI"
    KEGAGALAN_KELOLA = "KEGAGALAN_KELOLA"
    ANALISA_JALANKAN = "ANALISA_JALANKAN"
    ANALISA_EKSPOR = "ANALISA_EKSPOR"
    MODE_ATUR = "MODE_ATUR"
    SUMBER_KELOLA = "SUMBER_KELOLA"
    KB_KELOLA = "KB_KELOLA"
    STATUS_UBAH = "STATUS_UBAH"
    AUDIT_BACA = "AUDIT_BACA"
    PENGGUNA_KELOLA = "PENGGUNA_KELOLA"
    TANGGAPAN_TINJAU = "TANGGAPAN_TINJAU"
    DRAFT_PUBLIKASI = "DRAFT_PUBLIKASI"


class PeranPengguna(str, Enum):
    """Peran pengguna sistem HERO sesuai dokumen 08 §PERAN."""
    analis = "analis"
    admin_kb = "admin_kb"
    admin_sistem = "admin_sistem"
    pilot_user = "pilot_user"


# CATATAN ARSITEKTUR — Menunggu keputusan final Pak Faris untuk 4 hal berikut:
# 1. Apakah Admin KB / Admin Sistem juga mendapat hak Analis?
#    (Saat ini: dipisah ketat; Analis fokus analisa, Admin KB fokus repositori, Admin Sistem fokus sistem)
# 2. Apakah Pilot User boleh membaca KB?
#    (Saat ini: dibatasi ketat, Pilot User hanya memiliki izin TANGGAPAN_TINJAU)
# 3. Siapa yang boleh STATUS_UBAH?
#    (Saat ini: dialokasikan ke Admin KB)
# 4. Siapa yang boleh KB_BACA_NONPUBLIK?
#    (Saat ini: dialokasikan ke Analis dan Admin KB)
# 5. Siapa yang boleh menyetujui publikasi draft kajian (DRAFT_PUBLIKASI)?
#    (Saat ini: dialokasikan ke Admin KB)
#
# Saat ini dipilih opsi paling ketat. Perubahan kebijakan cukup dilakukan di dict HAK_AKSES_PERAN ini.
HAK_AKSES_PERAN: Dict[PeranPengguna, Set[Izin]] = {
    PeranPengguna.analis: {
        Izin.KB_BACA,
        Izin.KB_BACA_NONPUBLIK,
        Izin.DOKUMEN_UNGGAH,
        Izin.METADATA_KOREKSI,
        Izin.KEGAGALAN_KELOLA,
        Izin.ANALISA_JALANKAN,
        Izin.ANALISA_EKSPOR,
        Izin.MODE_ATUR,
        Izin.TANGGAPAN_TINJAU,
    },
    PeranPengguna.admin_kb: {
        Izin.KB_BACA,
        Izin.KB_BACA_NONPUBLIK,
        Izin.SUMBER_KELOLA,
        Izin.KB_KELOLA,
        Izin.STATUS_UBAH,
        Izin.DRAFT_PUBLIKASI,
    },
    PeranPengguna.admin_sistem: {
        Izin.MODE_ATUR,
        Izin.AUDIT_BACA,
        Izin.PENGGUNA_KELOLA,
    },
    PeranPengguna.pilot_user: {
        Izin.TANGGAPAN_TINJAU,
    },
}


def _resolve_role_enum(role: Any) -> Optional[PeranPengguna]:
    """Helper untuk memetakan string role ke PeranPengguna enum."""
    if isinstance(role, PeranPengguna):
        return role
    if isinstance(role, str) and role in PeranPengguna._value2member_map_:
        return PeranPengguna(role)
    return None


# Katalog izin untuk layar Pengaturan > User Management (urutan = urutan tampil).
# butuh = izin lain yang wajib ikut dimiliki supaya izin ini berguna.
KATALOG_IZIN: List[Dict[str, Any]] = [
    {
        "kode": Izin.KB_BACA.value,
        "label": "Baca Knowledge Base",
        "kelompok": "Knowledge Base",
        "keterangan": "Mencari dan membuka dokumen, kategori, serta ringkasan dashboard.",
        "butuh": [],
    },
    {
        "kode": Izin.KB_BACA_NONPUBLIK.value,
        "label": "Baca dokumen non-publik",
        "kelompok": "Knowledge Base",
        "keterangan": "Membuka dan mengunduh dokumen berklasifikasi non-publik.",
        "butuh": [Izin.KB_BACA.value],
    },
    {
        "kode": Izin.KB_KELOLA.value,
        "label": "Kelola Knowledge Base",
        "kelompok": "Knowledge Base",
        "keterangan": "Mengatur kategori, menempatkan dokumen ke folder, serta mengaktifkan atau menonaktifkan dokumen.",
        "butuh": [Izin.KB_BACA.value],
    },
    {
        "kode": Izin.STATUS_UBAH.value,
        "label": "Ubah status keberlakuan",
        "kelompok": "Knowledge Base",
        "keterangan": "Mengubah status keberlakuan regulasi, misalnya berlaku atau dicabut.",
        "butuh": [Izin.KB_BACA.value],
    },
    {
        "kode": Izin.DRAFT_PUBLIKASI.value,
        "label": "Setujui publikasi draft",
        "kelompok": "Knowledge Base",
        "keterangan": "Menyetujui publikasi draft kajian.",
        "butuh": [Izin.KB_BACA.value],
    },
    {
        "kode": Izin.DOKUMEN_UNGGAH.value,
        "label": "Unggah dokumen",
        "kelompok": "Ingest",
        "keterangan": "Mengunggah berkas PDF ke sistem secara manual.",
        "butuh": [],
    },
    {
        "kode": Izin.METADATA_KOREKSI.value,
        "label": "Koreksi metadata",
        "kelompok": "Ingest",
        "keterangan": "Memperbaiki data dokumen seperti judul, nomor, dan tahun, termasuk antrean yang perlu diperiksa.",
        "butuh": [Izin.KB_BACA.value],
    },
    {
        "kode": Izin.KEGAGALAN_KELOLA.value,
        "label": "Kelola kegagalan ingest",
        "kelompok": "Ingest",
        "keterangan": "Melihat dokumen yang gagal diproses, mencoba ulang, atau mengabaikannya.",
        "butuh": [],
    },
    {
        "kode": Izin.SUMBER_KELOLA.value,
        "label": "Kelola sumber data",
        "kelompok": "Ingest",
        "keterangan": "Mengatur situs dan folder sumber, serta menjalankan pemindaian dan penarikan dokumen.",
        "butuh": [],
    },
    {
        "kode": Izin.ANALISA_JALANKAN.value,
        "label": "Jalankan analisa",
        "kelompok": "Analisa",
        "keterangan": "Menjalankan analisa dan harmonisasi regulasi, serta melihat riwayatnya.",
        "butuh": [],
    },
    {
        "kode": Izin.ANALISA_EKSPOR.value,
        "label": "Ekspor hasil analisa",
        "kelompok": "Analisa",
        "keterangan": "Mengunduh hasil analisa dan harmonisasi sebagai berkas.",
        "butuh": [Izin.ANALISA_JALANKAN.value],
    },
    {
        "kode": Izin.TANGGAPAN_TINJAU.value,
        "label": "Tinjau tanggapan",
        "kelompok": "Analisa",
        "keterangan": "Menilai dan menanggapi temuan serta menyimpan versi draft tanggapan.",
        "butuh": [],
    },
    {
        "kode": Izin.MODE_ATUR.value,
        "label": "Atur mode Deterministik/AI",
        "kelompok": "Analisa",
        "keterangan": "Memilih cara kerja analisa: Deterministik atau AI.",
        "butuh": [],
    },
    {
        "kode": Izin.PENGGUNA_KELOLA.value,
        "label": "Kelola pengguna",
        "kelompok": "Administrasi",
        "keterangan": "Membuat akun, mengubah peran, dan mengatur hak akses semua pengguna.",
        "butuh": [],
    },
    {
        "kode": Izin.AUDIT_BACA.value,
        "label": "Baca audit log",
        "kelompok": "Administrasi",
        "keterangan": "Melihat catatan aktivitas pengguna di sistem.",
        "butuh": [],
    },
]


def hitung_izin(peran: Any, izin_khusus: Any, is_active: Any) -> Set[Izin]:
    """
    Menghitung himpunan izin dari nilai peran, izin khusus, dan status akun (tanpa perlu objek User,
    sehingga dapat dipakai untuk menguji dampak suatu perubahan sebelum disimpan):
    - akun nonaktif atau peran tak dikenal: himpunan kosong
    - izin_khusus None: bawaan HAK_AKSES_PERAN[peran]
    - izin_khusus list: hanya kode yang dikenal; kode lain diabaikan dan dicatat di log
    - izin_khusus berbentuk lain (data rusak): himpunan kosong, supaya tidak ada izin yang terbuka tanpa sengaja
    """
    role_enum = _resolve_role_enum(peran)
    if not is_active or not role_enum:
        return set()
    if izin_khusus is None:
        return set(HAK_AKSES_PERAN.get(role_enum, set()))
    return _saring_kode_izin(izin_khusus)


def _saring_kode_izin(izin_khusus: Any) -> Set[Izin]:
    """Mengambil kode izin yang dikenal dari nilai izin_khusus tersimpan; sisanya diabaikan."""
    if not isinstance(izin_khusus, list):
        logger.warning("[Izin] izin_khusus bukan daftar (%s); dianggap kosong", type(izin_khusus).__name__)
        return set()

    dikenal = {k for k in izin_khusus if isinstance(k, str) and k in Izin._value2member_map_}
    asing = [k for k in izin_khusus if not isinstance(k, str) or k not in dikenal]
    if asing:
        logger.warning("[Izin] Kode izin khusus tidak dikenal diabaikan: %s", [str(k)[:40] for k in asing])
    return {Izin(k) for k in dikenal}


def izin_efektif(user: Optional[Any]) -> Set[Izin]:
    """Satu-satunya sumber kebenaran izin akun: izin khusus bila ada, selain itu bawaan peran."""
    if not user:
        return set()
    return hitung_izin(
        getattr(user, "role", None),
        getattr(user, "izin_khusus", None),
        getattr(user, "is_active", False),
    )


def izin_khusus_dikenal(user: Any) -> Optional[List[str]]:
    """Izin khusus akun untuk respons API: None bila ikut peran, selain itu kode yang dikenal urut abjad."""
    if user.izin_khusus is None:
        return None
    return kode_urut(_saring_kode_izin(user.izin_khusus))


def izin_yang_kurang(daftar_izin: Any) -> List[str]:
    """Kode izin prasyarat ('butuh' di KATALOG_IZIN) yang belum ada di daftar_izin, urut abjad."""
    kode = set(kode_urut(daftar_izin))
    return sorted({b for entri in KATALOG_IZIN if entri["kode"] in kode for b in entri["butuh"]} - kode)


def kode_urut(daftar_izin: Any) -> List[str]:
    """Mengubah kumpulan Izin menjadi daftar kode unik urut abjad."""
    return sorted({iz.value for iz in daftar_izin})


def boleh_baca_nonpublik(user: Optional[Any] = None) -> bool:
    """
    Menentukan apakah pengguna diizinkan membaca dokumen non-publik:
    - auth_enabled=false: kembalikan not settings.protect_non_public_when_auth_disabled (perilaku sekarang)
    - auth_enabled=true: user aktif yang memiliki izin KB_BACA_NONPUBLIK
    """
    if not settings.auth_enabled:
        return not settings.protect_non_public_when_auth_disabled

    return Izin.KB_BACA_NONPUBLIK in izin_efektif(user)


def punya_izin(user: Optional[Any], izin: Izin) -> bool:
    """Helper untuk memeriksa apakah user aktif memiliki izin tertentu."""
    return izin in izin_efektif(user)


def check_non_public_access(doc: Any, user: Optional[Any] = None) -> None:
    """
    Memvalidasi akses ke dokumen non-publik.
    - Dokumen draft_kajian: tidak dikenakan pembatasan klasifikasi akses Publik/Non-publik.
    - Dokumen corpus_eksisting: akses non-publik wajib memiliki izin boleh_baca_nonpublik(user).
    """
    from app.models.enums import KlasifikasiAkses, PeranDokumen

    doc_role = getattr(doc, "document_role", None)
    if doc_role == PeranDokumen.draft_kajian or (isinstance(doc_role, str) and doc_role == "draft_kajian"):
        return None

    acc_class = getattr(doc, "access_classification", None)
    if acc_class == KlasifikasiAkses.non_publik or (isinstance(acc_class, str) and acc_class == "non_publik"):
        if not boleh_baca_nonpublik(user):
            if not settings.auth_enabled:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Dokumen non-publik hanya dapat dibuka setelah login diaktifkan.",
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "akses_ditolak", "izin": "KB_BACA_NONPUBLIK"},
            )


def perlu_salah_satu_izin(daftar_izin: list) -> Callable[..., Any]:
    """
    FastAPI dependency factory untuk memvalidasi pengguna memiliki minimal satu dari izin yang ditentukan:
    - auth_enabled=false: kembalikan None dan izinkan akses.
    - auth_enabled=true:
      - tanpa token / token tidak valid: 401
      - akun nonaktif: 401
      - izin efektif akun tidak memuat salah satu izin: 403 {"code": "akses_ditolak"}
    """
    from app.routers.auth import get_current_user

    def secured_dependency(
        user: Optional[Any] = Depends(get_current_user),
    ) -> Optional[Any]:
        if not settings.auth_enabled:
            return None

        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Otentikasi diperlukan",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not getattr(user, "is_active", False):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Akun pengguna tidak aktif",
                headers={"WWW-Authenticate": "Bearer"},
            )

        role = getattr(user, "role", None)
        allowed_perms = izin_efektif(user)

        if not any(iz in allowed_perms for iz in daftar_izin):
            izin_str = "/".join(iz.value if hasattr(iz, "value") else str(iz) for iz in daftar_izin)
            role_str = str(role) if role is not None else ""
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "akses_ditolak",
                    "izin": izin_str,
                    "peran": role_str,
                    "message": f"Akun Anda tidak memiliki izin ({izin_str}) untuk aksi ini.",
                },
            )

        return user

    return secured_dependency


def perlu_izin(izin: Izin) -> Callable[..., Any]:
    """
    FastAPI dependency factory untuk memvalidasi hak akses pengguna berdasarkan izin efektif akun:
    - auth_enabled=false: kembalikan None dan izinkan akses (tidak mengubah perilaku lama).
    - auth_enabled=true:
      - tanpa token / token tidak valid: 401
      - akun nonaktif: 401 "Akun pengguna tidak aktif"
      - izin efektif akun tidak memuat izin: 403 {"code": "akses_ditolak", "izin": "<nama izin>", "peran": "<peran>"}
    - Peran dan izin khusus dibaca dari DB setiap request, bukan dari klaim token, supaya perubahan langsung berlaku.
    """
    from app.routers.auth import get_current_user

    def secured_dependency(
        user: Optional[Any] = Depends(get_current_user),
    ) -> Optional[Any]:
        if not settings.auth_enabled:
            return None

        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Otentikasi diperlukan",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not getattr(user, "is_active", False):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Akun pengguna tidak aktif",
                headers={"WWW-Authenticate": "Bearer"},
            )

        role = getattr(user, "role", None)
        allowed_perms = izin_efektif(user)

        if izin not in allowed_perms:
            izin_str = izin.value if hasattr(izin, "value") else str(izin)
            role_str = str(role) if role is not None else ""
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "akses_ditolak",
                    "izin": izin_str,
                    "peran": role_str,
                    "message": f"Akun Anda tidak memiliki izin {izin_str} untuk aksi ini.",
                },
            )

        return user

    return secured_dependency


def perlu_izin_admin(izin: Izin) -> Callable[..., Any]:
    """
    Dependensi otorisasi untuk endpoint administratif (/users, /audit-logs) (Langkah 34):
    - AUTH_ENABLED=true: sama persis dengan perlu_izin(izin).
    - AUTH_ENABLED=false dan ADMIN_BUTUH_KUNCI_SAAT_AUTH_MATI=true:
      wajib menyertakan header X-Internal-API-Key yang cocok dengan INTERNAL_API_KEY.
      Tanpa/keliru -> 403 {"code": "butuh_login", "message": "Endpoint ini hanya tersedia saat login aktif (AUTH_ENABLED=true) atau dengan kunci internal."}
    - AUTH_ENABLED=false dan ADMIN_BUTUH_KUNCI_SAAT_AUTH_MATI=false:
      diizinkan tanpa token (perilaku lama).
    """
    import hmac
    from fastapi import Header
    from app.routers.auth import get_current_user

    base_check = perlu_izin(izin)

    def admin_secured_dependency(
        user: Optional[Any] = Depends(get_current_user),
        x_internal_api_key: Optional[str] = Header(None, alias="X-Internal-API-Key"),
    ) -> Optional[Any]:
        if settings.auth_enabled:
            return base_check(user=user)

        if settings.admin_butuh_kunci_saat_auth_mati:
            key = settings.internal_api_key or ""
            if not x_internal_api_key or not key or not hmac.compare_digest(x_internal_api_key, key):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "code": "butuh_login",
                        "message": "Endpoint ini hanya tersedia saat login aktif (AUTH_ENABLED=true) atau dengan kunci internal.",
                    },
                )
            return None

        return None

    return admin_secured_dependency
