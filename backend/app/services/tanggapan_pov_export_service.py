"""
app/services/tanggapan_pov_export_service.py
Ekspor draft tanggapan berbasis PoV unit (#82, US-58) ke DOCX/PDF.

Format awal mengikuti kop Catatan Dinas yang sudah disepakati (Weekly #10) dan memakai ulang perender
Catatan Dinas; format final menyusul setelah divalidasi pilot user (#29).
Sumber isi: `surat` pada laporan tanggapan layanan analisa (pipeline/hero/tanggapan/pov.py, `_surat`) yang
SUDAH disaring gerbang. Teks bebas dari pipeline (pembuka, isi, narasi, usulan) tidak diubah isinya.
Tanggapan analis per pasal (`sudah`) menggantikan usulan sistem pasal yang diisi (lihat build_tanggapan_pov_data).
Temuan UAT Fase 3-4 No 3-4: pasal yang masih berisi usulan sistem diberi PENANDA_USULAN_SISTEM, butir "Pokok
Tanggapan" diawali ringkasan "N dari M pasal telah ditanggapi analis", dan pernyataan "Draft / Rekomendasi"
(teks sama dengan layar) ditulis di bawah blok identitas. Yang ditambahkan backend hanya penanda, ringkasan,
dan pernyataan itu; teks bebas layanan analisa tetap apa adanya.
"""
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.config import settings
from app.models.document import Document
from app.schemas.catatan_dinas import _sanitize_string
from app.schemas.tanggapan import TanggapanPovEksporIn
from app.services.catatan_dinas_export_service import (
    ButirItem,
    CatatanDinasData,
    LampiranMatriks,
    PasalGroupItem,
    bersihkan_nama_berkas,
    format_tanggal_indonesia,
    get_letter_label,
    pilih_pernyataan_draft,
    rapikan_judul_ojk,
    render_catatan_dinas_docx,
    render_catatan_dinas_pdf,
    slug_judul_berkas,
)
from app.services.harmonisasi_export_service import FOOTER_URD

MEDIA_TYPE_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA_TYPE_PDF = "application/pdf"

AWALAN_HAL = "tanggapan atas "
AWALAN_HAL_USULAN = "usulan tanggapan atas "
# Butir penampung tanggapan analis. Sejak susunan keluaran yang diminta mitra (1 Des) butir itu bernama
# "Usulan Tanggapan"; nama lama tetap dikenali agar laporan tersimpan versi sebelumnya ikut terbaca.
JUDUL_BUTIR_USULAN = "usulan tanggapan"
JUDUL_BUTIR_POKOK = "pokok tanggapan"
JUDUL_BUTIR_TANGGAPAN = (JUDUL_BUTIR_USULAN, JUDUL_BUTIR_POKOK)
PEMBUKA_CADANGAN = "Bersama ini kami sampaikan tanggapan sebagai berikut:"
PENUTUP_CADANGAN = "Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih."

# Temuan UAT Fase 3-4 No 3: pasal yang masih berisi usulan sistem ditandai (opsi a: tetap diekspor).
PENANDA_USULAN_SISTEM = "[Usulan sistem — belum ditinjau analis]"
# Temuan UAT Fase 3-4 No 4: teks sama dengan catatan layar Draft Tanggapan (`laporan.catatan`, CATATAN di
# pipeline/hero/tanggapan/pov.py); dipakai bila laporan tidak memuat catatan berlabel "Draft / Rekomendasi".
PERNYATAAN_DRAFT_TANGGAPAN = (
    "Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan "
    "disunting analis sebelum dikirim; keputusan final tetap kewenangan unit."
)

# UAT 4.13: tanggal kosong memakai tanggal hari ini (WIB, UTC+7, tanpa musim panas) sesuai petunjuk di dialog
# ekspor ("tanggal bawaan sistem"), bukan titik-titik.
WIB = timezone(timedelta(hours=7))


def tanggal_bawaan_hari_ini() -> date:
    return datetime.now(WIB).date()


_SPASI = re.compile(r"\s+")
_KATA_BERISI = re.compile(r"\w{3,}")
_BARIS_BARU = re.compile(r"\r\n|\r|\n")


def _teks(val: Any) -> str:
    """Nilai teks dari laporan ML apa adanya; None/bukan teks menjadi string (tanpa mengubah isi)."""
    if val is None:
        return ""
    return val if isinstance(val, str) else str(val)


def hal_bawaan_tanggapan(hal_surat: Any, judul_dokumen: str) -> str:
    """
    Hal bawaan bila pengguna tidak mengisi: `surat.hal` dengan bagian judulnya dirapikan gaya OJK
    (pola sama dengan resolve_default_hal); awalan "Tanggapan atas" dipertahankan.
    Tanpa `surat.hal`: "Tanggapan atas <judul dokumen dirapikan>".
    """
    hal = _teks(hal_surat).strip()
    if not hal:
        judul = rapikan_judul_ojk(judul_dokumen.strip()) or judul_dokumen.strip()
        return f"Tanggapan atas {judul}".strip()
    pola = next((a for a in (AWALAN_HAL_USULAN, AWALAN_HAL) if hal.lower().startswith(a)), None)
    if pola:
        awalan, judul = hal[: len(pola)], hal[len(pola):].strip()
        return f"{awalan}{rapikan_judul_ojk(judul) or judul}"
    return rapikan_judul_ojk(hal) or hal


def _nama_pasal(val: Any, idx: int) -> str:
    nama = _teks(val).strip()
    if not nama:
        return f"Pasal ke-{idx + 1}"
    if re.match(r"^\d", nama):
        return f"Pasal {nama}"
    return nama


def kunci_pasal(pasal: Any) -> str:
    """
    Kunci pencocokan pasal, setara `_kunci()` pipeline (pipeline/hero/tanggapan/pov.py): spasi dirapatkan,
    awalan "Pasal " dibuang tanpa peduli huruf besar, lalu huruf besar semua. "Pasal 5", "pasal  5", "5" -> "5".
    """
    return re.sub(r"^pasal\s+", "", _SPASI.sub(" ", _teks(pasal)).strip(), flags=re.IGNORECASE).upper()


def tanggapan_analis_terisi(teks: Any) -> bool:
    """Aturan sama dengan `periksa_kelengkapan()` pipeline: memuat minimal satu kata >= 3 karakter alfanumerik."""
    return isinstance(teks, str) and bool(_KATA_BERISI.search(teks))


def _bersihkan_tanggapan_analis(teks: str) -> str:
    """
    Isi teks analis tidak diubah: hanya strip, buang karakter kontrol yang tidak valid di DOCX/PDF, dan baris
    baru diganti spasi (paragraf pasal di PDF tidak merender baris baru, jadi DOCX dan PDF dibuat sama).
    """
    return _BARIS_BARU.sub(" ", _sanitize_string(teks) or "").strip()


def peta_tanggapan_analis(sudah: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """`sudah` (pasal -> teks) menjadi {kunci_pasal: teks bersih}, hanya teks yang terisi. Kunci kembar: yang terakhir dipakai (sama dengan pipeline)."""
    hasil: Dict[str, str] = {}
    for pasal, teks in (sudah or {}).items():
        if not tanggapan_analis_terisi(teks):
            continue
        bersih = _bersihkan_tanggapan_analis(teks)
        kunci = kunci_pasal(pasal)
        if bersih and kunci:
            hasil[kunci] = bersih
    return hasil


def _pasal_tambahan_analis(
    daftar_surat: List[Any], pasal_berdampak: Any, tanggapan: Dict[str, str]
) -> List[Dict[str, Any]]:
    """
    Pasal berdampak (mis. tidak wajib) yang diisi analis tetapi tidak ada di daftar pasal surat, urut sesuai
    laporan. Hanya `pasal` dan `narasi` yang dipakai; usulan sistem diganti teks analis di _kelompok_pasal.
    """
    if not tanggapan or not isinstance(pasal_berdampak, list):
        return []
    sudah_ada = {kunci_pasal(ps.get("pasal")) for ps in daftar_surat if isinstance(ps, dict)}
    tambahan: List[Dict[str, Any]] = []
    for ps in pasal_berdampak:
        if not isinstance(ps, dict):
            continue
        kunci = kunci_pasal(ps.get("pasal"))
        if kunci and kunci in tanggapan and kunci not in sudah_ada:
            sudah_ada.add(kunci)
            tambahan.append({"pasal": ps.get("pasal"), "narasi": ps.get("narasi")})
    return tambahan


def bangun_lampiran_matriks(lampiran: Any, tanggapan: Optional[Dict[str, str]] = None) -> Optional[LampiranMatriks]:
    """Lampiran matriks per pasal dari `surat.lampiran` pipeline (kop, Pembahasan, Usulan Tanggapan,
    lampiran matriks — susunan yang diminta mitra 1 Des).

    Kolom "Usulan Tanggapan" memakai teks analis bila pasal itu sudah diisi, sama seperti butir surat;
    pasal yang masih berisi usulan sistem diberi PENANDA_USULAN_SISTEM. Laporan lama tanpa `lampiran`
    menghasilkan None (berkas tanpa halaman lampiran).
    """
    if not isinstance(lampiran, dict):
        return None
    baris_sumber = [b for b in (lampiran.get("baris") or []) if isinstance(b, dict)]
    if not baris_sumber:
        return None
    tanggapan = tanggapan or {}
    kolom = [str(k) for k in (lampiran.get("kolom") or [])] or [
        "Pasal", "Pembahasan", "Temuan Harmonisasi", "Usulan Tanggapan"]
    baris: List[List[str]] = []
    for b in baris_sumber:
        nama = _teks(b.get("pasal")).strip() or "-"
        halaman = b.get("halaman")
        if isinstance(halaman, int) and not isinstance(halaman, bool):
            nama = f"{nama}\n(hal. {halaman})"
        temuan = _teks(b.get("temuan")).strip()
        pembanding = _teks(b.get("pembanding")).strip()
        sel_temuan = f"{temuan} — {pembanding}" if temuan and pembanding else (temuan or "-")
        teks_analis = tanggapan.get(kunci_pasal(b.get("pasal")))
        usulan = teks_analis or _teks(b.get("usulan")).strip()
        if usulan and not teks_analis:
            usulan = f"{usulan} {PENANDA_USULAN_SISTEM}"
        if lampiran.get("bentuk") == "batang_tubuh":
            batang = _teks(b.get("batang_tubuh")).strip()
            baris.append([f"{nama}\n{batang}".strip(), _teks(b.get("penjelasan")).strip() or "-",
                          _teks(b.get("tanggapan")).strip() or "-", usulan or "-"])
            continue
        baris.append([nama, _teks(b.get("pembahasan")).strip() or "-", sel_temuan, usulan or "-"])
    return LampiranMatriks(judul=_teks(lampiran.get("judul")).strip() or "Matriks Tanggapan per Pasal",
                           kolom=kolom, baris=baris)


def _urai_gabungan(daftar: List[Any], tanggapan: Dict[str, str]) -> List[Any]:
    """Butir gabungan ("Pasal 9, Pasal 14") dipecah bila analis menanggapi salah satu pasalnya, agar
    teks analis menempel pada pasalnya sendiri."""
    hasil: List[Any] = []
    for ps in daftar:
        anggota = ps.get("anggota") if isinstance(ps, dict) else None
        if isinstance(anggota, list) and any(
            isinstance(a, dict) and kunci_pasal(a.get("pasal")) in tanggapan for a in anggota
        ):
            hasil.extend(anggota)
        else:
            hasil.append(ps)
    return hasil


def _butir_polos(label_awal: int, teks: List[Any], penanda: Optional[str]) -> List[PasalGroupItem]:
    """Butir berhuruf yang bukan pasal (hal yang diatur, kalimat dukungan, klausul penutup)."""
    hasil = []
    for i, t in enumerate(x for x in teks if _teks(x).strip()):
        label = get_letter_label(label_awal + i)
        hasil.append(PasalGroupItem(pasal_label=label, kutipan_paragraf=f"{label} {_teks(t).strip()}",
                                    temuan_items=[], penanda=penanda))
    return hasil


def _kelompok_pasal(daftar: List[Any], tanggapan: Optional[Dict[str, str]] = None,
                    tampil: Optional[str] = None, mulai: int = 0) -> List[PasalGroupItem]:
    """
    Satu PasalGroupItem per pasal: "a. Pasal N" + narasi + usulan (+ "(temuan harmonisasi: …)").
    Narasi pipeline umumnya diawali nama pasal ("Pasal 5 mengatur …"), maka label huruf cukup
    diletakkan di depannya agar nama pasal tidak tertulis dua kali.
    Bila analis mengisi tanggapan pasal itu (`tanggapan`, hasil peta_tanggapan_analis), teks analis
    MENGGANTIKAN usulan sistem; pasal yang tidak diisi tetap memakai usulan sistem dan diberi
    PENANDA_USULAN_SISTEM (tepat di bawah paragraf pasal). Pasal yang diisi analis tanpa penanda.
    """
    tanggapan = tanggapan or {}
    hasil: List[PasalGroupItem] = []
    pasal_valid = [ps for ps in daftar if isinstance(ps, dict)]
    for idx, ps in enumerate(pasal_valid, start=mulai):
        huruf = get_letter_label(idx)
        nama = _nama_pasal(ps.get("pasal"), idx)
        label = f"{huruf} {nama}"

        narasi = _teks(ps.get("uraian") if tampil == "surat" else ps.get("narasi"))
        teks_analis = tanggapan.get(kunci_pasal(ps.get("pasal")))
        usulan = teks_analis or _teks(ps.get("usulan"))
        # `tampil` dari butir surat: "narasi" (butir Pembahasan) atau "usulan" (butir Usulan Tanggapan).
        # Tanpa `tampil`, keduanya digabung seperti susunan butir "Pokok Tanggapan" yang lama.
        if tampil == "narasi":
            bagian = [narasi] if narasi.strip() else []
        elif tampil == "usulan":
            bagian = [usulan] if usulan.strip() else []
        else:
            bagian = [t for t in (narasi, usulan) if t.strip()]
        temuan = _teks(ps.get("temuan")).strip()
        if temuan and tampil not in ("usulan", "surat"):
            bagian.append(f"(temuan harmonisasi: {temuan})")
        isi = " ".join(bagian)

        if not isi:
            paragraf = label
        elif tampil == "surat" and narasi.strip():
            paragraf = f"{huruf} {isi}"
        elif tampil != "usulan" and narasi.startswith(nama):
            paragraf = f"{huruf} {isi}"
        else:
            paragraf = f"{label}: {isi}"
        # Penanda "usulan sistem" hanya pada butir yang memuat usulan (di butir Pembahasan tidak relevan).
        penanda = None if (tampil == "narasi" or teks_analis) else PENANDA_USULAN_SISTEM
        hasil.append(
            PasalGroupItem(
                pasal_label=label,
                kutipan_paragraf=paragraf,
                temuan_items=[],
                penanda=penanda,
            )
        )
    return hasil


def ringkasan_tanggapan_analis(ditanggapi: int, total: int, tidak_dimuat: int = 0) -> Optional[str]:
    """
    Ringkasan di awal butir "Pokok Tanggapan" (temuan UAT Fase 3-4 No 3).
    `ditanggapi` = pasal yang memuat teks analis; `tidak_dimuat` = isian `sudah` yang tidak tertulis ke berkas
    (kunci tidak cocok dengan pasal mana pun, kunci ganda, atau isi tanpa kata bermakna).
    """
    if total <= 0:
        return None
    if ditanggapi >= total:
        kalimat = f"Seluruh {total} pasal telah ditanggapi analis."
    else:
        kalimat = (
            f"{ditanggapi} dari {total} pasal telah ditanggapi analis. Pasal lainnya berisi usulan sistem yang "
            "belum ditinjau dan wajib ditelaah sebelum dokumen digunakan."
        )
    if tidak_dimuat > 0:
        kalimat += (
            f" Sebanyak {tidak_dimuat} isian tanggapan analis tidak dimuat karena tidak cocok dengan pasal "
            "pada draft tanggapan ini atau isinya belum memadai."
        )
    return kalimat


def _hitung_pasal(daftar: List[Any], tanggapan: Dict[str, str]) -> Tuple[int, int]:
    """
    UAT 4.13: (jumlah pasal, pasal yang ditanggapi analis), dihitung PER PASAL seperti layar Draft Tanggapan.
    Butir gabungan pipeline ("Pasal 9, Pasal 14", dengan `anggota`) dihitung sebanyak anggotanya, bukan satu,
    agar "N dari M pasal" sama dengan jumlah pasal wajib di layar. Yang ditanggapi = pasal yang teks analisnya
    tertulis di berkas (kunci cocok dengan peta_tanggapan_analis), tidak bergantung pada penanda tampilan.
    """
    total = ditanggapi = 0
    for ps in daftar:
        if not isinstance(ps, dict):
            continue
        anggota = [a for a in (ps.get("anggota") or []) if isinstance(a, dict)]
        banyak = len(anggota) or 1
        total += banyak
        if kunci_pasal(ps.get("pasal")) in tanggapan:
            ditanggapi += banyak
    return total, ditanggapi


def _jumlah_isian_terisi(sudah: Optional[Dict[str, Any]]) -> int:
    """Isian `sudah` yang tidak kosong (aturan sama dengan hitungan "N pasal ditanggapi" pada versi di layar)."""
    return sum(1 for k, v in (sudah or {}).items() if str(k).strip() and isinstance(v, str) and v.strip())


def jumlah_pasal_surat(surat: Dict[str, Any]) -> int:
    total = 0
    for butir in surat.get("butir") or []:
        if isinstance(butir, dict) and isinstance(butir.get("pasal"), list):
            total += sum(1 for ps in butir["pasal"] if isinstance(ps, dict))
    return total


def build_tanggapan_pov_data(
    doc: Document,
    payload: TanggapanPovEksporIn,
    laporan: Dict[str, Any],
    sudah: Optional[Dict[str, Any]] = None,
) -> CatatanDinasData:
    """
    Menyusun struktur antara Catatan Dinas dari `surat` laporan tanggapan (tersaring) dan isian form.

    `sudah` = tanggapan analis per pasal yang SAMA dengan yang diteruskan ke layanan analisa (body, atau
    versi tersimpan). Pada butir "Pokok Tanggapan", teks analis yang terisi menggantikan usulan sistem pasal
    itu; pasal berdampak yang diisi analis tetapi tidak ada di daftar pasal surat ditambahkan setelahnya.
    Kunci yang tidak cocok dengan pasal mana pun diabaikan.
    """
    surat = laporan.get("surat") if isinstance(laporan.get("surat"), dict) else {}
    tanggapan = peta_tanggapan_analis(sudah)
    judul_dokumen = doc.title or f"Dokumen #{doc.id}"

    yth = payload.yth or _teks(surat.get("kepada")).strip() or settings.cd_default_yth
    dari = payload.dari or _teks(surat.get("dari")).strip() or settings.cd_default_dari
    sifat = payload.sifat or settings.cd_default_sifat
    lampiran_matriks = bangun_lampiran_matriks(surat.get("lampiran"), tanggapan)
    mitra = surat.get("gaya") == "catatan_dinas"
    lampiran_bawaan = settings.cd_default_lampiran
    if lampiran_matriks:
        lampiran_bawaan = "Satu Set Berkas" if mitra else "1 (satu) lembar matriks tanggapan"
    lampiran = payload.lampiran or lampiran_bawaan
    hal = payload.hal or hal_bawaan_tanggapan(surat.get("hal"), judul_dokumen)
    tanggal_str = format_tanggal_indonesia(payload.tanggal or tanggal_bawaan_hari_ini())

    identitas_rows = [
        ("Yth.", yth),
        ("Dari", dari),
        ("Sifat", sifat),
        ("Lampiran", lampiran),
        ("Hal", hal),
        ("Tanggal", tanggal_str),
    ]

    catatan_akses = _teks(laporan.get("catatan_akses")).strip() if laporan.get("harmonisasi_disaring") is True else ""

    butir_list: List[ButirItem] = []
    butir_valid = [b for b in (surat.get("butir") or []) if isinstance(b, dict)]
    # Butir penampung tanggapan analis: "Usulan Tanggapan" (nama lama: "Pokok Tanggapan"), atau butir
    # terakhir yang memiliki daftar pasal. Pasal tambahan analis ditambahkan ke SEMUA butir berdaftar
    # pasal agar butir Pembahasan dan Usulan Tanggapan memuat pasal yang sama.
    butir_pokok = next(
        (b for b in butir_valid
         if isinstance(b.get("pasal"), list) and _teks(b.get("judul")).strip().lower() in JUDUL_BUTIR_TANGGAPAN),
        next((b for b in reversed(butir_valid) if isinstance(b.get("pasal"), list)), None),
    )
    jumlah_pasal: Dict[int, int] = {}  # butir -> banyaknya PASAL (anggota gabungan dihitung satu-satu, tanpa butir polos)
    jumlah_ditanggapi: Dict[int, int] = {}
    for idx, b in enumerate(butir_valid):
        nomor = b.get("nomor") if isinstance(b.get("nomor"), int) and not isinstance(b.get("nomor"), bool) else idx + 1
        daftar_pasal = b.get("pasal") if isinstance(b.get("pasal"), list) else None
        awal = _butir_polos(0, b.get("awal") or [], PENANDA_USULAN_SISTEM)
        kelompok: List[PasalGroupItem] = list(awal)
        if daftar_pasal is not None:
            daftar_pasal = _urai_gabungan(daftar_pasal, tanggapan)
            sudah_ada = daftar_pasal + [a for ps in daftar_pasal if isinstance(ps, dict)
                                        for a in (ps.get("anggota") or [])]
            daftar_pasal = daftar_pasal + _pasal_tambahan_analis(sudah_ada, laporan.get("pasal_berdampak"), tanggapan)
            pasal_kelompok = _kelompok_pasal(daftar_pasal, tanggapan, _teks(b.get("tampil")).strip() or None,
                                             mulai=len(kelompok))
            jumlah_pasal[len(butir_list)], jumlah_ditanggapi[len(butir_list)] = _hitung_pasal(daftar_pasal, tanggapan)
            kelompok += pasal_kelompok
        kelompok += _butir_polos(len(kelompok), b.get("rincian") or [], None)
        kelompok += _butir_polos(len(kelompok), b.get("akhir") or [], PENANDA_USULAN_SISTEM)
        butir_list.append(
            ButirItem(
                nomor=nomor,
                judul_butir=_teks(b.get("judul")),
                paragraf_utama=_teks(b.get("isi")),
                pasal_groups=kelompok if (daftar_pasal is not None or kelompok) else None,
                paragraf_penutup=_teks(b.get("paragraf_penutup")).strip() or None,
            )
        )

    # Ringkasan tanggapan analis di awal butir penampung tanggapan. Pasal dihitung dari butir itu saja:
    # butir Pembahasan memuat daftar pasal yang sama, jadi menjumlahkan semua butir menghitung ganda.
    berpasal = [i for i in jumlah_pasal if jumlah_pasal[i]]
    indeks_pokok = next(
        (i for i in berpasal if butir_list[i].judul_butir.strip().lower() in JUDUL_BUTIR_TANGGAPAN),
        berpasal[-1] if berpasal else None,
    )
    if indeks_pokok is not None:
        ditanggapi = jumlah_ditanggapi[indeks_pokok]
        butir_list[indeks_pokok].catatan_awal = ringkasan_tanggapan_analis(
            ditanggapi, jumlah_pasal[indeks_pokok], max(0, _jumlah_isian_terisi(sudah) - ditanggapi)
        )

    if catatan_akses and butir_list:
        sasaran = next(
            (bi for bi in butir_list if bi.judul_butir.strip().lower() in JUDUL_BUTIR_TANGGAPAN),
            next((bi for bi in butir_list if bi.pasal_groups is not None), butir_list[-1]),
        )
        sasaran.paragraf_penutup = " ".join(x for x in (sasaran.paragraf_penutup, catatan_akses) if x)

    return CatatanDinasData(
        nomor_cd=payload.nomor_cd or settings.cd_placeholder_nomor_cd,
        is_konsep=False,
        identitas_rows=identitas_rows,
        kalimat_pembuka=_teks(surat.get("pembuka")) or PEMBUKA_CADANGAN,
        butir_items=butir_list,
        kalimat_penutup=_teks(surat.get("penutup")) or PENUTUP_CADANGAN,
        penandatangan_jabatan=payload.penandatangan_jabatan or "…",
        penandatangan_nama=payload.penandatangan_nama or "…",
        penandatangan_nip=payload.penandatangan_nip or "…",
        footer_urd=FOOTER_URD,
        ai_footnote=None,
        tampilkan_judul_butir=not mitra,
        tata_letak_mitra=mitra,
        tembusan_kp=_teks(surat.get("tembusan_kp")).strip() or None,
        pernyataan_draft=pilih_pernyataan_draft(laporan.get("catatan"), PERNYATAAN_DRAFT_TANGGAPAN),
        lampiran_matriks=lampiran_matriks,
    )


def generate_tanggapan_pov_filename(doc: Document, profil: Optional[str], ext: str) -> Tuple[str, str]:
    """
    Format nama berkas: Draft_Tanggapan_<profil>_<slug judul>.<ext> (pola generate_catatan_dinas_filename).
    Mengembalikan (filename_ascii, filename_utf8).
    """
    bagian_profil = slug_judul_berkas(profil or "") or "bawaan"
    slug = slug_judul_berkas(doc.title or f"dokumen_{doc.id}")
    raw_name = f"Draft_Tanggapan_{bagian_profil}_{slug}.{ext}"
    return bersihkan_nama_berkas(raw_name, ext, f"Draft_Tanggapan_dokumen_{doc.id}.{ext}")


def export_tanggapan_pov(
    doc: Document,
    payload: TanggapanPovEksporIn,
    laporan: Dict[str, Any],
    profil: Optional[str],
    sudah: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, str, Dict[str, str], int]:
    """
    Merender laporan tanggapan tersaring ke DOCX/PDF. `sudah`: lihat build_tanggapan_pov_data.
    Returns: (content_bytes, media_type, headers, jumlah_pasal)
    """
    data = build_tanggapan_pov_data(doc, payload, laporan, sudah)

    fmt = (payload.format or "docx").lower().strip()
    if fmt == "docx":
        content_bytes = render_catatan_dinas_docx(data)
        media_type = MEDIA_TYPE_DOCX
    elif fmt == "pdf":
        content_bytes = render_catatan_dinas_pdf(data)
        media_type = MEDIA_TYPE_PDF
    else:
        raise ValueError(f"Format '{fmt}' tidak didukung. Pilihan format: docx, pdf.")

    ascii_name, utf8_name = generate_tanggapan_pov_filename(doc, profil, fmt)
    content_disp = f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{urllib.parse.quote(utf8_name)}'
    headers = {
        "Content-Disposition": content_disp,
        "X-Tanggapan-Harmonisasi-Disaring": "true" if laporan.get("harmonisasi_disaring") is True else "false",
    }
    surat = laporan.get("surat") if isinstance(laporan.get("surat"), dict) else {}
    return content_bytes, media_type, headers, jumlah_pasal_surat(surat)
