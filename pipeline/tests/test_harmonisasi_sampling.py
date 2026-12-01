"""Penilaian lembar sampling validasi DPEA (M3, #74)."""
from __future__ import annotations

import pytest
from openpyxl import Workbook

from hero.harmonisasi.sampling import laporan_markdown, nilai_sampling

# Harus sama dengan backend/scripts/buat_lembar_sampling.py headers_sampel.
HEADERS = ["No", "Dokumen draf", "Pasal draf", "Kutipan draf", "Peraturan pembanding", "Pasal pembanding",
           "Jenis", "Keyakinan", "Kutipan pembanding", "Tautan PDF pembanding",
           "Bunyi pasal sesuai? (Ya/Tidak)", "Jenis temuan sesuai? (Ya/Tidak)", "Catatan validator"]


def _lembar(path, rows, headers=HEADERS):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sampel"
    ws.append(headers)
    for r in rows:
        d = dict(zip(("draf", "pasal", "jenis", "bunyi", "label", "catatan"), r))
        ws.append([1, d["draf"], d["pasal"], "x", "POJK 1/2020", "Pasal 2", d["jenis"], "Tinggi", "y", "",
                   d["bunyi"], d["label"], d["catatan"]])
    wb.create_sheet("Petunjuk")
    wb.save(path)
    return path


def test_header_sesuai_skrip_backend():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "backend/scripts/buat_lembar_sampling.py").read_text()
    for h in HEADERS:
        assert f'"{h}"' in src


def test_hitung_persen_lulus_dan_jawaban_kosong(tmp_path):
    p = _lembar(tmp_path / "a.xlsx", [
        ("Draft A", "Pasal 1", "Tumpang Tindih", "Ya", "Ya", None),
        ("Draft A", "Pasal 2", "Kontradiktif", "Ya", "Tidak", "bukan kontradiksi, beda subjek"),
        ("Draft B", "Pasal 5", "Selaras / Melengkapi", "ya", "YA", None),
        ("Draft B", "Pasal 9", "Tumpang Tindih", "Tidak", "Ya", None),
        ("Draft B", "Pasal 11", "Tumpang Tindih", "", "Ragu", None),
    ])
    r = nilai_sampling([p]).ringkas()
    assert r["baris"] == 5 and r["belum_dijawab"] == 1
    assert r["jenis_temuan_sesuai"] == {"sesuai": 3, "dinilai": 4, "persen": 75.0}
    assert r["bunyi_pasal_sesuai"]["persen"] == 75.0
    assert r["keduanya_sesuai"] == {"sesuai": 2, "dinilai": 4, "persen": 50.0}
    assert r["per_jenis"]["Kontradiktif"]["persen"] == 0.0
    assert r["lulus"] is True
    md = laporan_markdown(nilai_sampling([p]))
    assert "LULUS" in md and "beda subjek" in md


def test_kolom_bergeser_tetap_terbaca_dan_lembar_asing_ditolak(tmp_path):
    geser = ["Catatan validator"] + [h for h in HEADERS if h != "Catatan validator"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Sampel"
    ws.append(geser)
    row = dict.fromkeys(geser, "")
    row.update({"Jenis": "Tumpang Tindih", "Bunyi pasal sesuai? (Ya/Tidak)": "Tidak",
                "Jenis temuan sesuai? (Ya/Tidak)": "Tidak"})
    ws.append([row[h] for h in geser])
    wb.save(tmp_path / "g.xlsx")
    r = nilai_sampling([tmp_path / "g.xlsx"]).ringkas()
    assert r["jenis_temuan_sesuai"]["persen"] == 0.0 and r["lulus"] is False

    Workbook().save(tmp_path / "asing.xlsx")
    with pytest.raises(ValueError, match="Sampel"):
        nilai_sampling([tmp_path / "asing.xlsx"])


def test_cli_terdaftar():
    from typer.testing import CliRunner

    from hero.cli import app
    assert CliRunner().invoke(app, ["harmonisasi", "nilai-sampling", "--help"]).exit_code == 0
