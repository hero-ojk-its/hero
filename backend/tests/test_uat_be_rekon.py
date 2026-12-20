"""
tests/test_uat_be_rekon.py
Perbaikan BE dari rekon UAT headless (Desember 2026). Semua data REKAAN.

1.1  Rincian status keberlakuan Dashboard = Total (corpus eksisting saja, draft tidak ikut).
4.13 Catatan Dinas Tanggapan PoV: tanggal kosong = tanggal hari ini (WIB); "N dari M pasal" dihitung per pasal.
3.17 Label "DRAFT / REKOMENDASI" di ekspor laporan harmonisasi DOCX, CSV, dan JSON.
"""
from datetime import date
import uuid

import pytest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.document import Document
from app.schemas.tanggapan import TanggapanPovEksporIn
from app.services import tanggapan_pov_export_service as pov
from app.models.enums import (
    KlasifikasiAkses,
    PeranDokumen,
    StatusKeberlakuan,
    StatusPemrosesan,
)


def _dok(db: Session, **kw) -> Document:
    rnd = uuid.uuid4().hex[:10]
    data = dict(
        title=f"Dokumen Rekaan {rnd}",
        regulation_number=f"{rnd}/POJK.01/2023",
        regulation_type="POJK",
        regulation_year=2023,
        release_date=date(2023, 3, 1),
        file_path_pdf=f"kb/POJK/2023/{rnd}.pdf",
        file_hash=f"hash_rekon_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
    )
    data.update(kw)
    doc = Document(**data)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
# UAT 1.1: rincian status keberlakuan hanya corpus eksisting
# ---------------------------------------------------------------------------
def test_uat11_rincian_status_sama_dengan_total(client: TestClient, db_session: Session):
    _dok(db_session, status_keberlakuan=StatusKeberlakuan.berlaku)
    _dok(db_session, status_keberlakuan=StatusKeberlakuan.berlaku)
    _dok(db_session, status_keberlakuan=StatusKeberlakuan.dicabut)
    _dok(db_session, status_keberlakuan=StatusKeberlakuan.tidak_diketahui)
    # Draft kajian (berbagai status) tidak boleh ikut rincian
    for st in (StatusKeberlakuan.tidak_diketahui, StatusKeberlakuan.berlaku, StatusKeberlakuan.belum_berlaku):
        _dok(db_session, document_role=PeranDokumen.draft_kajian, status_keberlakuan=st,
             access_classification=KlasifikasiAkses.non_publik, regulation_type=None,
             file_path_pdf=f"pdf/_inbox/draf_{uuid.uuid4().hex[:8]}.pdf")
    # Nonaktif dan lampiran juga tidak ikut (seperti Total)
    _dok(db_session, is_active=False, deactivated_reason="Rekaan nonaktif")
    _dok(db_session, is_attachment=True, attachment_label="Abstrak")

    resp = client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200, resp.text
    kb = resp.json()["kb"]

    assert kb["corpus_documents"] == 4
    assert kb["draft_documents"] == 3
    assert kb["by_status_keberlakuan"] == {
        "berlaku": 2, "diubah": 0, "dicabut": 1, "tidak_diketahui": 1, "belum_berlaku": 0,
    }
    assert sum(kb["by_status_keberlakuan"].values()) == kb["corpus_documents"]


# ---------------------------------------------------------------------------
# UAT 4.13: tanggal bawaan & hitungan "N dari M pasal" di Catatan Dinas Tanggapan PoV
# ---------------------------------------------------------------------------
def _ps(nama: str, **kw) -> dict:
    return {"pasal": nama, "narasi": f"{nama} mengatur hal rekaan.", "usulan": f"Usulan sistem {nama}.", **kw}


def _laporan_gabungan() -> dict:
    """5 pasal wajib; Pasal 9 & Pasal 14 serta Pasal 20 & Pasal 21 digabung pipeline (usulan sama) -> 3 butir."""
    gab_9_14 = _ps("Pasal 9, Pasal 14", anggota=[_ps("Pasal 9"), _ps("Pasal 14")])
    gab_20_21 = _ps("Pasal 20, Pasal 21", anggota=[_ps("Pasal 20"), _ps("Pasal 21")])
    daftar = [_ps("Pasal 5"), gab_9_14, gab_20_21]
    return {
        "surat": {
            "butir": [
                {"nomor": 1, "judul": "Pembahasan", "isi": "Pembahasan rekaan.", "tampil": "narasi", "pasal": daftar},
                {"nomor": 2, "judul": "Usulan Tanggapan", "isi": "Usulan rekaan.", "tampil": "usulan", "pasal": daftar},
            ],
        },
        "pasal_berdampak": [_ps(n, wajib=True) for n in ("Pasal 5", "Pasal 9", "Pasal 14", "Pasal 20", "Pasal 21")]
        + [_ps("Pasal 30", wajib=False)],
    }


def _ringkasan(data) -> str:
    pokok = next(b for b in data.butir_items if b.judul_butir == "Usulan Tanggapan")
    return pokok.catatan_awal


def _doc() -> Document:
    return Document(id=4130, title="RPOJK Rekaan Tanggapan")


def test_uat413_tanggal_kosong_pakai_hari_ini_wib(monkeypatch):
    monkeypatch.setattr(pov, "tanggal_bawaan_hari_ini", lambda: date(2026, 12, 20))
    data = pov.build_tanggapan_pov_data(_doc(), TanggapanPovEksporIn(), _laporan_gabungan())
    assert dict(data.identitas_rows)["Tanggal"] == "20 Desember 2026"


def test_uat413_tanggal_diisi_tetap_dipakai():
    data = pov.build_tanggapan_pov_data(_doc(), TanggapanPovEksporIn(tanggal=date(2026, 11, 13)), _laporan_gabungan())
    assert dict(data.identitas_rows)["Tanggal"] == "13 November 2026"


def test_uat413_tanggal_bawaan_zona_wib(monkeypatch):
    """23.30 UTC tanggal 19 = 06.30 WIB tanggal 20: tanggal Catatan Dinas mengikuti WIB."""
    from datetime import datetime, timezone

    class _Jam(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 19, 23, 30, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(pov, "datetime", _Jam)
    assert pov.tanggal_bawaan_hari_ini() == date(2026, 12, 20)


@pytest.mark.parametrize(
    "sudah, harapan",
    [
        # Tanpa tanggapan: 5 pasal wajib (bukan 3 butir)
        (None, "0 dari 5 pasal telah ditanggapi analis."),
        # Pasal 9 ditanggapi: gabungan dipecah, tetap 5 pasal
        ({"Pasal 9": "Tanggapan analis rekaan pasal sembilan."}, "1 dari 5 pasal telah ditanggapi analis."),
        # Pasal 5 dan Pasal 20 ditanggapi
        ({"Pasal 5": "Tanggapan analis rekaan lima.", "Pasal 20": "Tanggapan analis rekaan dua puluh."},
         "2 dari 5 pasal telah ditanggapi analis."),
        # Seluruh pasal wajib ditanggapi
        ({n: f"Tanggapan analis rekaan {n}." for n in ("Pasal 5", "Pasal 9", "Pasal 14", "Pasal 20", "Pasal 21")},
         "Seluruh 5 pasal telah ditanggapi analis."),
        # Pasal non-wajib yang diisi analis ikut tertulis di surat, jadi ikut dihitung (6 pasal)
        ({"Pasal 5": "Tanggapan analis rekaan lima.", "Pasal 30": "Tanggapan analis rekaan tiga puluh."},
         "2 dari 6 pasal telah ditanggapi analis."),
    ],
    ids=["kosong", "pecah_gabungan", "dua_pasal", "seluruh", "tambahan_non_wajib"],
)
def test_uat413_ringkasan_dihitung_per_pasal(sudah, harapan):
    data = pov.build_tanggapan_pov_data(_doc(), TanggapanPovEksporIn(), _laporan_gabungan(), sudah)
    assert _ringkasan(data).startswith(harapan)
    assert "tidak dimuat" not in _ringkasan(data)


# ---------------------------------------------------------------------------
# UAT 3.17: label draft di ekspor laporan harmonisasi DOCX / CSV / JSON
# ---------------------------------------------------------------------------
def _data_harmonisasi(jumlah: int = 2) -> dict:
    return {
        "versi": "1.0",
        "ringkasan": {"total_temuan": jumlah, "per_jenis": {"baru": jumlah}},
        "temuan": [
            {"id": f"t-{i}", "jenis": "baru", "judul": f"Temuan rekaan {i}", "pasal_draft": f"Pasal {i}",
             "pembanding": {"nomor": "POJK 9 2023"}, "pasal_pembanding": "Pasal 30", "kunci_temuan": f"k{i}"}
            for i in range(1, jumlah + 1)
        ],
    }


def test_uat317_label_di_docx():
    import io
    from datetime import datetime, timezone
    import docx
    from app.services.harmonisasi_export_service import LABEL_DRAFT_HARMONISASI, export_harmonisasi_to_docx

    isi = export_harmonisasi_to_docx(_doc(), _data_harmonisasi(), "deterministik", None, datetime.now(timezone.utc))
    paragraf = [p.text for p in docx.Document(io.BytesIO(isi)).paragraphs]
    assert paragraf[0] == "Laporan Harmonisasi"
    assert paragraf[1] == LABEL_DRAFT_HARMONISASI  # tepat di bawah judul
    assert LABEL_DRAFT_HARMONISASI == "DRAFT / REKOMENDASI — keluaran sistem bukan keputusan"


def test_uat317_label_di_csv_tanpa_mengubah_struktur():
    import csv
    import io
    from app.services.harmonisasi_export_service import LABEL_DRAFT_HARMONISASI, export_harmonisasi_to_csv

    isi = export_harmonisasi_to_csv(_data_harmonisasi(2))
    assert isi.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(isi.decode("utf-8-sig"))))
    assert len(rows) == 3  # tetap 1 header + 1 baris per temuan
    header = rows[0]
    # Kolom lama tidak bergeser; Keterangan ditambahkan di akhir
    assert header[:11] == ["No", "Jenis", "Pasal Draft", "Peraturan Pembanding", "Pasal Pembanding",
                           "Uraian Temuan", "Keyakinan", "Penilaian Analis", "Catatan Analis", "Dinilai Oleh",
                           "Kunci Temuan"]
    assert header[-1] == "Keterangan" and len(header) == 12
    for r in rows[1:]:
        assert len(r) == 12 and r[-1] == LABEL_DRAFT_HARMONISASI
    assert [r[0] for r in rows[1:]] == ["1", "2"]


def test_uat317_label_di_json(monkeypatch):
    import json
    from app.services import harmonisasi_export_service as hes

    data = _data_harmonisasi(1)
    monkeypatch.setattr(hes, "muat_data_harmonisasi_tersimpan", lambda **kw: (data, "deterministik", None, 7))
    isi, media, _headers, jumlah = hes.export_harmonisasi(db=None, doc=_doc(), format_type="json")
    payload = json.loads(isi)
    assert payload["label"] == hes.LABEL_DRAFT_HARMONISASI
    # Kunci lama tetap ada dan tidak berubah bentuk
    assert set(payload) == {"label", "metadata", "draft", "ringkasan", "temuan", "versi"}
    assert payload["metadata"]["run_id"] == 7 and payload["temuan"] == data["temuan"]
    assert jumlah == 1 and media.startswith("application/json")
