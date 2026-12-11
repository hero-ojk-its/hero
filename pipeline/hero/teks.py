"""Pemotongan kutipan teks pasal, dipakai harmonisasi dan draft tanggapan PoV.

Temuan QA 8 Desember 2026: kutipan dipotong terlalu pendek (320 / 260 karakter) dan terpotong di
tengah kalimat, lalu tanda titiknya berdampingan dengan elipsis ("…."). Panjang bawaan dinaikkan
ke ±600 karakter dan potongan diusahakan jatuh di akhir kalimat.
"""
from __future__ import annotations

import re

# Akhir kalimat: titik/titik dua/titik koma lalu spasi, TETAPI bukan singkatan atau nomor
# ("No. 11", "Pasal 1.", "a.") — karakter sebelum titik harus huruf/angka minimal dua.
# "(?<!\b[a-z])": penanda butir "a." / "c." bukan akhir kalimat.
_AKHIR_KALIMAT = re.compile(r"(?<=[a-z0-9\)])(?<!\b[a-z])[.;:](?=\s)")
_SPASI = re.compile(r"\s+")
# Batas bawah potongan yang masih dianggap "cukup panjang" bila dipotong di akhir kalimat.
_MIN_RASIO = 0.6


def potong_kutipan(teks: str, n: int = 600, *, elipsis: str = " …") -> str:
    """Kutipan paling panjang ``n`` karakter, diusahakan berakhir di akhir kalimat.

    Teks yang lebih pendek dari ``n`` dikembalikan utuh tanpa elipsis. Bila tidak ada akhir
    kalimat di paruh belakang jendela, potongan jatuh di batas kata. Tanda baca di ujung
    potongan dibuang agar tidak muncul "…." atau ", …".
    """
    t = _SPASI.sub(" ", teks or "").strip()
    if len(t) <= n:
        return t
    jendela = t[:n]
    batas = [m.end() for m in _AKHIR_KALIMAT.finditer(jendela) if m.end() >= n * _MIN_RASIO]
    if batas:
        # Potongan sudah berupa kalimat utuh: tidak perlu elipsis.
        return jendela[:batas[-1]].strip()
    return jendela.rsplit(" ", 1)[0].rstrip(" ,;:.") + elipsis


# Kata yang mendahului RUJUKAN ke bagian lain, bukan judul bagian baru: "sebagaimana dimaksud
# dalam BAB III", "diatur dalam Pasal II", "pada Bagian Kedua". Temuan QA 8 Des: pemotong judul
# menggantung ikut memakan rujukan seperti ini, padahal teks pasalnya belum habis — dan teks
# itulah yang dipakai untuk PENCOCOKAN harmonisasi.
_PENANDA_RUJUKAN = frozenset("""
dalam pada dengan dan atau ke dari di sampai hingga dimaksud diatur ditetapkan disebut sesuai
menurut terhadap bagi atas termasuk meliputi yaitu yakni juncto jo huruf angka ayat butir
""".split())


def potong_di_judul(teks: str, pola_judul: "re.Pattern[str]") -> str:
    """Buang judul bagian yang menggantung di ekor ``teks``, tanpa memakan rujukan antar-bagian.

    ``pola_judul`` mencocokkan AWAL judulnya saja (tanpa ``.*$``); potongan diambil mulai dari
    posisi cocok pertama yang TIDAK didahului kata rujukan seperti "dalam" atau "dimaksud".
    """
    t = teks or ""
    for m in pola_judul.finditer(t):
        kata = re.findall(r"[\w%]+", t[:m.start()])
        if kata and kata[-1].lower() in _PENANDA_RUJUKAN:
            continue
        return t[:m.start()]
    return t
