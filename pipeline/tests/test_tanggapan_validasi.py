"""Lembar validasi pilot user Tanggapan PoV (M4): buta, recall terukur, penilaian."""
from __future__ import annotations

from openpyxl import load_workbook

from hero.tanggapan.pov import load_profiles, pilih_profil, susun_tanggapan
from hero.tanggapan.validasi import (
    SHEET_KUNCI,
    SHEET_NILAI,
    laporan_markdown,
    nilai_lembar,
    susun_rencana,
    tulis_lembar,
)

PROFIL = pilih_profil(load_profiles(None))
UMUM = [{"number": str(n), "page": n, "text": f"Direksi wajib menyelenggarakan rapat umum pemegang saham "
         f"tahunan ke-{n} paling lambat 6 (enam) bulan setelah tahun buku berakhir."} for n in range(20, 32)]
ARTS = [
    {"number": "5", "page": 3, "text": "(1) Bank wajib menerapkan manajemen risiko teknologi informasi secara "
     "efektif. (2) Bank wajib menyampaikan laporan insiden siber kepada Otoritas Jasa Keuangan paling "
     "lambat 1 (satu) hari kerja setelah insiden diketahui."},
    {"number": "9", "page": 5, "text": "Bank dilarang menempatkan sistem elektronik pada pusat data di luar "
     "wilayah Indonesia, kecuali memperoleh persetujuan Otoritas Jasa Keuangan."},
    {"number": "10", "page": 6, "text": "=HYPERLINK(\"x\") Bank wajib menjaga kerahasiaan data pribadi "
     "nasabah yang dikelola melalui sistem elektronik."},
] + UMUM


def _laporan():
    return susun_tanggapan("Rancangan POJK tentang Uji", ARTS, PROFIL, None, sertakan_tidak_berdampak=True)


def test_rencana_memuat_semua_yang_ditandai_dan_sampel_tak_ditandai():
    r = susun_rencana(_laporan(), sampel_tidak=5, seed=1)
    kelompok = [b["kelompok"] for b in r.baris]
    assert kelompok.count("ditandai") == 3
    assert kelompok.count("sampel_tak_ditandai") == 5
    assert r.tidak_ditandai_total == 12
    # deterministik
    assert [b["pasal"] for b in susun_rencana(_laporan(), sampel_tidak=5, seed=1).baris] == \
           [b["pasal"] for b in r.baris]


def test_lembar_buta_kunci_tersembunyi_dan_aman_rumus(tmp_path):
    p = tulis_lembar(susun_rencana(_laporan(), sampel_tidak=3), tmp_path / "l.xlsx")
    wb = load_workbook(p)
    nilai = wb[SHEET_NILAI]
    header = [c.value for c in nilai[1]]
    assert not any("sistem" in (h or "").lower() or "tingkat" in (h or "").lower() for h in header)
    assert wb[SHEET_KUNCI].sheet_state == "hidden"
    kutipan = [r[3] for r in nilai.iter_rows(min_row=2, values_only=True)]
    assert all(not str(k).startswith("=") for k in kutipan)


def _isi(path, jawab):
    wb = load_workbook(path)
    kunci = {r[0]: r for r in wb[SHEET_KUNCI].iter_rows(min_row=2, values_only=True) if r and r[0] != "meta"}
    ws = wb[SHEET_NILAI]
    for row in ws.iter_rows(min_row=2):
        k = kunci[row[0].value]
        row[4].value, row[5].value = jawab(k)
    wb.save(path)


def test_nilai_presisi_recall_dan_wajib(tmp_path):
    p = tulis_lembar(susun_rencana(_laporan(), sampel_tidak=4, seed=3), tmp_path / "l.xlsx")

    def jawab(k):
        pasal, kelompok, wajib = k[1], k[8], k[4]
        if kelompok == "ditandai":
            # pilot setuju kecuali Pasal 9 (anggap tidak berdampak)
            return ("Tidak", "Tidak") if pasal == "Pasal 9" else ("Ya", wajib)
        return ("Tidak", "Tidak")

    _isi(p, jawab)
    r = nilai_lembar([p]).ringkas()
    assert r["pasal_dinilai"] == 7
    assert abs(r["presisi_berdampak"] - 2 / 3) < 1e-9
    assert r["perkiraan_recall_berdampak"] == 1.0      # sampel tak ditandai semuanya "Tidak"
    assert r["topik_paling_sering_salah"]
    assert "Presisi" in laporan_markdown(nilai_lembar([p]))


def test_recall_diperkirakan_dari_sampel(tmp_path):
    p = tulis_lembar(susun_rencana(_laporan(), sampel_tidak=4, seed=3), tmp_path / "l.xlsx")
    _isi(p, lambda k: ("Ya", "Ragu"))                  # semua berdampak; wajib ragu → tak dihitung
    r = nilai_lembar([p]).ringkas()
    # 4/4 sampel "Ya" dari 12 tak ditandai → 12 terlewat; TP 3 → recall 3/15
    assert r["perkiraan_pasal_terlewat"] == 12.0
    assert abs(r["perkiraan_recall_berdampak"] - 3 / 15) < 1e-9
    assert r["wajib"]["tp"] + r["wajib"]["fp"] + r["wajib"]["fn"] + r["wajib"]["tn"] == 0


def test_cli_terdaftar():
    from typer.testing import CliRunner

    from hero.cli import app
    for cmd in ("lembar", "nilai"):
        res = CliRunner().invoke(app, ["tanggapan", cmd, "--help"])
        assert res.exit_code == 0
