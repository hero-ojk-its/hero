"""Pengisian ``identity_key`` backend (``hero bridge identitas``).

Kasus uji diambil dari dokumen produksi 3 Des 2026: 567 dokumen aktif tanpa
kunci, di antaranya 181 UU dan 170 PBI, plus 28 dokumen yang jenisnya tidak
cocok dengan nomornya.
"""
from __future__ import annotations

from hero.bridge import identitas


def _row(doc_id, jenis, nomor, tahun, kunci=None, judul="X"):
    return {"id": doc_id, "regulation_type": jenis, "regulation_number": nomor,
            "regulation_year": tahun, "identity_key": kunci, "page_count": 10, "title": judul}


def test_jenis_yang_tak_ditebak_backend_mendapat_kunci():
    lap = identitas.susun_laporan([
        _row(1, "UU", "40", 2014, None),                    # backend sengaja tak menebak UU
        _row(2, "PBI", "14/14/PBI/2012", 2012, None),       # seri BI: 14/14, bukan 14
        _row(3, "POJK", "11/POJK.03/2022", 2022, None),
    ])
    by = {r["document_id"]: r["identity_key"] for r in lap.isi}
    assert by[1] == "UU|40|2014"
    assert by[2] == "PBI|14/14|2012"
    assert by[3] == "POJK|11|2022"
    assert lap.ringkas()["per_jenis"] == {"UU": 1, "PBI": 1, "POJK": 1}


def test_kunci_yang_sudah_sama_tidak_dikirim_ulang():
    lap = identitas.susun_laporan([_row(1, "POJK", "11/POJK.03/2022", 2022, "POJK|11|2022")])
    assert lap.isi == [] and lap.sudah_sama == 1 and lap.items() == []


def test_kunci_berbeda_dilaporkan_dan_hanya_ditimpa_bila_diminta():
    lap = identitas.susun_laporan([_row(1, "PBI", "14/14/PBI/2012", 2012, "PBI|14|2012")])
    assert lap.isi == [] and len(lap.beda) == 1
    assert lap.beda[0]["identity_key_backend"] == "PBI|14|2012"
    assert lap.beda[0]["terbaca"] == "PBI|14/14|2012"
    assert lap.items() == []                                  # bawaan: tidak menimpa
    assert lap.items(perbaiki_beda=True) == [{"document_id": 1, "identity_key": "PBI|14/14|2012"}]


def test_jenis_yang_tak_cocok_dengan_nomor_dilaporkan_tanpa_diperbaiki():
    # Produksi #1586: nomor 11/3/PBI/2009 tersimpan berjenis SE.
    lap = identitas.susun_laporan([_row(1586, "SE", "11/3/PBI/2009", 2009, None)])
    assert lap.jenis_beda[0]["jenis"] == "SE"
    assert lap.jenis_beda[0]["jenis_di_nomor"] == "PBI"
    # Identitas tetap memakai kode di dalam nomor, bukan kolom jenis yang salah.
    assert lap.isi[0]["identity_key"] == "PBI|11/3|2009"


def test_nomor_tak_terbaca_dilaporkan_bukan_ditebak():
    lap = identitas.susun_laporan([_row(1, "POJK", None, 2020, None),
                                   _row(2, None, "tanpa pola", None, None)])
    assert lap.isi == [] and len(lap.tak_terbaca) == 2


def test_kiriman_dipecah_per_500_dan_hasilnya_dijumlahkan():
    class Klien:
        def __init__(self):
            self.ukuran = []

        def patch_document_identity(self, items):
            self.ukuran.append(len(items))
            return {"updated": len(items), "not_found": [], "duplicates": [{"x": 1}]}

    items = [{"document_id": i, "identity_key": f"UU|{i}|2020"} for i in range(1200)]
    k = Klien()
    res = identitas.kirim(k, items)
    assert k.ukuran == [500, 500, 200]
    assert res["updated"] == 1200 and res["permintaan"] == 3 and res["duplicates"] == 3


def test_draft_kajian_dan_lampiran_tidak_ikut_dibaca():
    # Penjagaannya ada di SQL: draft kajian bukan peraturan, lampiran tak berkunci.
    assert "draft_kajian" in identitas.DOC_SQL and "NOT d.is_attachment" in identitas.DOC_SQL
    assert "d.is_active" in identitas.DOC_SQL
