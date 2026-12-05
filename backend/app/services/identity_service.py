"""
app/services/identity_service.py
Layanan untuk resolusi identitas dokumen dan kunci kanonik peraturan.
"""
from typing import Optional, Union

from app.services.identitas_regulasi import ref_for_record


def fallback_identity_key(
    regulation_type: Optional[str],
    regulation_number: Optional[str],
    regulation_year: Optional[Union[int, str]] = None,
) -> Optional[str]:
    """
    Cadangan pembangkit kunci identitas kanonik (JENIS|NOMOR|TAHUN) bila kunci_identitas
    tidak dikirim oleh lapisan data.

    Memakai identitas kanonik lapisan data (`identitas_regulasi.ref_for_record`, salinan persis
    pipeline/hero/graph/identity.py) untuk SEMUA jenis, sehingga kunci backend sama dengan kunci
    relasi (`DocumentRelation.source_key/target_key`) dan `hero bridge identitas`. Contoh:
    - POJK "11/POJK.03/2022" -> POJK|11|2022; POJK "36 Tahun 2024" -> POJK|36|2024
    - KMK "426/KMK.06/2003" -> KMK|426|2003; UU "21 Tahun 2011" -> UU|21|2011
    - PBI "7/1/PBI/2005" -> PBI|7/1|2005; Bapepam "KEP-208/BL/2012" -> BAPEPAM|KEP-208/BL|2012
    Kode jenis di dalam nomor dan tahun di dalam nomor lebih diutamakan daripada kolom
    regulation_type / regulation_year (perilaku pipeline). Nomor kosong atau tidak terbaca -> None.

    Jenis dan nomor dipangkas lebih dulu (" POJK " tidak boleh menghasilkan kunci berspasi);
    tahun berupa teks angka diubah ke int.
    """
    jenis = regulation_type.strip() if isinstance(regulation_type, str) else None
    nomor = regulation_number.strip() if isinstance(regulation_number, str) else None
    if not nomor:
        return None

    tahun: Optional[int] = None
    if isinstance(regulation_year, int) and not isinstance(regulation_year, bool):
        tahun = regulation_year
    elif isinstance(regulation_year, str) and regulation_year.strip().isdigit():
        tahun = int(regulation_year.strip())

    ref = ref_for_record(jenis or None, nomor, tahun)
    return ref.key if ref else None
