"""Susunan keluaran draft tanggapan PoV yang diminta mitra (1 Des): kop, Pembahasan, Usulan
Tanggapan, lampiran matriks.

Butir surat dari pipeline kini membawa `tampil` ("narasi" / "usulan") sehingga satu daftar pasal
tampil dua kali dengan isi berbeda, dan `surat.lampiran` menjadi halaman lampiran matriks.
Laporan lama (butir "Latar Belakang" / "Pokok Tanggapan", tanpa `tampil` dan `lampiran`) tetap
diekspor seperti sebelumnya — diuji di test_ekspor_tanggapan_pov.py.
"""
import io
from types import SimpleNamespace
from typing import Any

import docx
import pytest

from app.schemas.tanggapan import TanggapanPovEksporIn
from app.services.catatan_dinas_export_service import render_catatan_dinas_docx, render_catatan_dinas_pdf
from app.services.tanggapan_pov_export_service import (
    PENANDA_USULAN_SISTEM,
    bangun_lampiran_matriks,
    build_tanggapan_pov_data,
)

JUDUL = "Rancangan POJK tentang Keamanan Siber Bank Umum"
NARASI_5 = "Pasal 5 ayat (2) mengatur pelaporan insiden siber paling lambat 1 (satu) hari kerja."
USULAN_5 = "Kami mengusulkan agar jangka waktu pelaporan diselaraskan."
NARASI_9 = "Pasal 9 mengatur larangan penempatan pusat data di luar wilayah Indonesia."
USULAN_9 = "Kami mengusulkan agar cakupan larangan dirumuskan lebih jelas."
PEMBANDING = "Pasal 23 POJK Nomor 11 Tahun 2022 tentang Penyelenggaraan Teknologi Informasi"


def _laporan() -> dict[str, Any]:
    pasal = [
        {"pasal": "Pasal 5", "halaman": 3, "narasi": NARASI_5, "usulan": USULAN_5,
         "temuan": "Kontradiktif", "dasar": []},
        {"pasal": "Pasal 9", "halaman": 5, "narasi": NARASI_9, "usulan": USULAN_9,
         "temuan": None, "dasar": []},
    ]
    return {
        "versi": "0.2-rekaan",
        "profil": {"id": "it", "nama": "Unit Bisnis IT"},
        "draft": {"judul": JUDUL, "perihal": "Rekaan", "pasal": 4},
        "surat": {
            "kepada": "Kepala Departemen", "dari": "Analis Eksekutif",
            "hal": f"Tanggapan atas {JUDUL}", "tanggal": "(diisi manual)",
            "pembuka": "Bersama ini kami sampaikan tanggapan sebagai berikut:",
            "butir": [
                {"nomor": 1, "judul": "Pembahasan", "isi": "Draft terdiri atas 4 pasal yang terbaca.",
                 "pasal": pasal, "tampil": "narasi"},
                {"nomor": 2, "judul": "Usulan Tanggapan", "isi": "Kami mengusulkan sebagai berikut:",
                 "pasal": pasal, "tampil": "usulan"},
            ],
            "penutup": "Demikian kami sampaikan.",
            "lampiran": {
                "judul": "Matriks Tanggapan per Pasal",
                "kolom": ["Pasal", "Pembahasan", "Temuan Harmonisasi", "Usulan Tanggapan"],
                "baris": [
                    {"pasal": "Pasal 5", "halaman": 3, "tingkat": "tinggi", "pembahasan": NARASI_5,
                     "temuan": "Kontradiktif", "pembanding": PEMBANDING, "usulan": USULAN_5,
                     "wajib": True, "dasar": []},
                    {"pasal": "Pasal 9", "halaman": 5, "tingkat": "sedang", "pembahasan": NARASI_9,
                     "temuan": None, "pembanding": None, "usulan": USULAN_9, "wajib": True, "dasar": []},
                ],
            },
        },
        "pasal_berdampak": [
            {"pasal": "Pasal 5", "halaman": 3, "narasi": NARASI_5, "usulan": USULAN_5, "wajib": True},
            {"pasal": "Pasal 9", "halaman": 5, "narasi": NARASI_9, "usulan": USULAN_9, "wajib": True},
        ],
        "kelengkapan": {"wajib": 2, "keterangan": "rekaan"},
        "ringkasan": {"pasal_draft": 4, "pasal_berdampak": 2},
        "catatan": "Draft / Rekomendasi — rekaan.",
    }


@pytest.fixture
def doc() -> Any:
    return SimpleNamespace(id=2008, title=JUDUL)


def test_butir_pembahasan_hanya_narasi_usulan_hanya_usulan(doc):
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan(), None)
    pembahasan, usulan = data.butir_items[0], data.butir_items[1]
    assert (pembahasan.judul_butir, usulan.judul_butir) == ("Pembahasan", "Usulan Tanggapan")

    teks_pembahasan = " ".join(pg.kutipan_paragraf for pg in pembahasan.pasal_groups)
    assert NARASI_5 in teks_pembahasan and "(temuan harmonisasi: Kontradiktif)" in teks_pembahasan
    assert USULAN_5 not in teks_pembahasan
    # butir Pembahasan belum memuat usulan, jadi penanda "usulan sistem" tidak dicetak di situ
    assert [pg.penanda for pg in pembahasan.pasal_groups] == [None, None]

    teks_usulan = " ".join(pg.kutipan_paragraf for pg in usulan.pasal_groups)
    assert USULAN_5 in teks_usulan and USULAN_9 in teks_usulan
    assert NARASI_5 not in teks_usulan
    assert all(pg.penanda == PENANDA_USULAN_SISTEM for pg in usulan.pasal_groups)


def test_ringkasan_analis_tidak_dihitung_ganda_dan_menggantikan_usulan(doc):
    """Dua butir memuat daftar pasal yang sama: hitungan "N dari M" memakai butir Usulan Tanggapan."""
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan(),
                                    {"Pasal 5": "Unit setuju, jangka waktu agar 3 hari kerja."})
    pembahasan, usulan = data.butir_items[0], data.butir_items[1]
    assert pembahasan.catatan_awal is None
    assert usulan.catatan_awal is not None and "1 dari 2 pasal" in usulan.catatan_awal
    teks_usulan = " ".join(pg.kutipan_paragraf for pg in usulan.pasal_groups)
    assert "Unit setuju, jangka waktu agar 3 hari kerja." in teks_usulan and USULAN_5 not in teks_usulan
    assert [pg.penanda for pg in usulan.pasal_groups] == [None, PENANDA_USULAN_SISTEM]


def test_lampiran_matriks_dan_baris_kop(doc):
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan(),
                                    {"Pasal 5": "Unit setuju, 3 hari kerja."})
    assert ("Lampiran", "1 (satu) lembar matriks tanggapan") in data.identitas_rows
    lm = data.lampiran_matriks
    assert lm.kolom == ["Pasal", "Pembahasan", "Temuan Harmonisasi", "Usulan Tanggapan"]
    assert [b[0] for b in lm.baris] == ["Pasal 5\n(hal. 3)", "Pasal 9\n(hal. 5)"]
    assert lm.baris[0][2] == f"Kontradiktif — {PEMBANDING}" and lm.baris[1][2] == "-"
    # kolom usulan mengikuti isian analis; pasal tanpa isian ditandai usulan sistem
    assert lm.baris[0][3] == "Unit setuju, 3 hari kerja."
    assert lm.baris[1][3].endswith(PENANDA_USULAN_SISTEM)


def test_laporan_tanpa_lampiran_tidak_menghasilkan_halaman_lampiran(doc):
    laporan = _laporan()
    del laporan["surat"]["lampiran"]
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), laporan, None)
    assert data.lampiran_matriks is None
    assert not any(label == "Lampiran" and "matriks" in nilai for label, nilai in data.identitas_rows)
    assert bangun_lampiran_matriks(None) is None
    assert bangun_lampiran_matriks({"baris": []}) is None


def test_berkas_docx_dan_pdf_memuat_tabel_lampiran(doc):
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan(), None)
    berkas = docx.Document(io.BytesIO(render_catatan_dinas_docx(data)))
    assert any("MATRIKS TANGGAPAN PER PASAL" in p.text for p in berkas.paragraphs)
    tabel = berkas.tables[-1]
    assert [c.text for c in tabel.rows[0].cells] == ["Pasal", "Pembahasan", "Temuan Harmonisasi",
                                                     "Usulan Tanggapan"]
    assert len(tabel.rows) == 3  # kepala + 2 pasal
    assert render_catatan_dinas_pdf(data).startswith(b"%PDF")


def _laporan_catatan_dinas() -> dict[str, Any]:
    """Bentuk laporan dengan `gaya: catatan_dinas` (susunan contoh keluaran mitra)."""
    def pasal(n, usulan):
        return {"pasal": f"Pasal {n}", "halaman": n, "uraian": f"Pada Pasal {n} disebutkan bahwa rekaan.",
                "narasi": "rekaan", "usulan": usulan, "temuan": None, "dasar": []}

    gabung = {"pasal": "Pasal 9, Pasal 14", "uraian": "Pada Pasal 9 dan Pasal 14 diatur ketentuan rekaan.",
              "usulan": USULAN_9, "anggota": [pasal(9, USULAN_9), pasal(14, USULAN_9)]}
    laporan = _laporan()
    laporan["surat"].update({
        "gaya": "catatan_dinas", "hal": f"Usulan Tanggapan atas {JUDUL}", "tembusan_kp": "KODE.UJI",
        "butir": [
            {"nomor": 1, "judul": "Latar Belakang", "isi": "Melalui nota dinas dimaksud, rekaan."},
            {"nomor": 2, "judul": "Pokok Pengaturan", "isi": "Hal yang diatur:", "rincian": ["Ketentuan Umum"]},
            {"nomor": 3, "judul": "Usulan Tanggapan", "isi": "Kami mengusulkan:", "tampil": "surat",
             "pasal": [pasal(5, USULAN_5), gabung], "awal": ["Dukungan rekaan."], "akhir": ["Klausul rekaan."],
             "paragraf_penutup": "Detail tanggapan sebagaimana matriks terlampir."},
        ],
        "lampiran": {"judul": "Matriks Tanggapan", "bentuk": "batang_tubuh",
                     "kolom": ["Batang Tubuh", "Penjelasan", "Tanggapan", "Usulan Perubahan"],
                     "baris": [{"pasal": "Pasal 5", "batang_tubuh": "Bunyi rekaan.", "tanggapan": "Analisis rekaan.",
                                "usulan": USULAN_5}]},
    })
    return laporan


def test_gaya_catatan_dinas_butir_berhuruf_dan_gabungan_dipecah_bila_ditanggapi(doc):
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan_catatan_dinas(), None)
    usulan = data.butir_items[2]
    teks = [pg.kutipan_paragraf for pg in usulan.pasal_groups]
    assert [t[:2] for t in teks] == ["a.", "b.", "c.", "d."]
    assert "Dukungan rekaan." in teks[0] and "Klausul rekaan." in teks[3]
    # UAT 4.13: dihitung per pasal (gabungan "Pasal 9, Pasal 14" = 2 pasal), butir polos a./d. tidak dihitung
    assert "2 dari" not in usulan.catatan_awal and "0 dari 3 pasal" in usulan.catatan_awal
    assert ("Lampiran", "Satu Set Berkas") in data.identitas_rows
    assert dict(data.identitas_rows)["Hal"].startswith("Usulan Tanggapan atas ")
    assert data.tata_letak_mitra and not data.tampilkan_judul_butir
    assert data.lampiran_matriks.baris[0][:3] == ["Pasal 5\nBunyi rekaan.", "-", "Analisis rekaan."]

    diisi = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), _laporan_catatan_dinas(),
                                     {"Pasal 14": "Unit mengusulkan perubahan rekaan."})
    teks = [pg.kutipan_paragraf for pg in diisi.butir_items[2].pasal_groups]
    assert len(teks) == 5 and "Unit mengusulkan perubahan rekaan." in teks[3]

    berkas = docx.Document(io.BytesIO(render_catatan_dinas_docx(data)))
    assert round(berkas.sections[0].page_width / 36000) == 216 and len(berkas.sections) == 2
    assert berkas.sections[1].page_width > berkas.sections[1].page_height
    assert any(p.text == "KP: KODE.UJI" for p in berkas.paragraphs)
    assert render_catatan_dinas_pdf(data).startswith(b"%PDF")


def test_pdf_tidak_gagal_untuk_pasal_yang_sangat_panjang(doc):
    """Bunyi pasal panjang di sel matriks pernah melebihi tinggi halaman -> LayoutError."""
    laporan = _laporan_catatan_dinas()
    laporan["surat"]["lampiran"]["baris"][0]["batang_tubuh"] = "ketentuan rekaan yang panjang sekali " * 600
    data = build_tanggapan_pov_data(doc, TanggapanPovEksporIn(), laporan, None)
    assert render_catatan_dinas_pdf(data).startswith(b"%PDF")
