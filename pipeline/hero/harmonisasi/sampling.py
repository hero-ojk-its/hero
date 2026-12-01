"""Nilai lembar sampling validasi manual DPEA (M3, #74, FR-HRM-12).

Lembar dibuat ``backend/scripts/buat_lembar_sampling.py`` (sheet ``Sampel``).
Validator mengisi dua kolom per temuan:

* ``Bunyi pasal sesuai? (Ya/Tidak)``  apakah kutipan & nomor pasal pembanding akurat
* ``Jenis temuan sesuai? (Ya/Tidak)`` apakah label (Tumpang Tindih, Kontradiktif, …) tepat

Kolom dibaca berdasarkan **nama header**, bukan posisi, supaya lembar yang
kolomnya digeser validator tetap terbaca. Jawaban kosong/ragu tidak dihitung
(dilaporkan terpisah) — menghitungnya sebagai "Tidak" akan menghukum mesin
atas pertanyaan yang belum dijawab.

Kriteria lulus yang diusulkan (LAPORAN_M3_HARMONISASI.md §5): ≥ 70% temuan
sampel dinilai sesuai, sejalan dengan target recall FR-HRM-12.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

SHEET = "Sampel"
TARGET = 0.70
_KOL = {
    "draf": "dokumen draf",
    "pasal": "pasal draf",
    "jenis": "jenis",
    "bunyi": "bunyi pasal sesuai",
    "label": "jenis temuan sesuai",
    "catatan": "catatan validator",
}


def _jawab(v: Any) -> bool | None:
    s = str(v or "").strip().lower()
    if s in ("ya", "y", "yes", "sesuai", "1", "true", "benar"):
        return True
    if s in ("tidak", "t", "no", "n", "tidak sesuai", "0", "false", "salah"):
        return False
    return None


@dataclass
class _Hitung:
    ya: int = 0
    n: int = 0

    def tambah(self, v: bool | None) -> None:
        if v is not None:
            self.n += 1
            self.ya += v

    @property
    def rasio(self) -> float | None:
        return self.ya / self.n if self.n else None


@dataclass
class HasilSampling:
    baris: int = 0
    bunyi: _Hitung = field(default_factory=_Hitung)
    label: _Hitung = field(default_factory=_Hitung)
    keduanya: _Hitung = field(default_factory=_Hitung)
    per_jenis: dict[str, _Hitung] = field(default_factory=dict)
    per_draf: dict[str, _Hitung] = field(default_factory=dict)
    belum_dijawab: int = 0
    catatan: list[str] = field(default_factory=list)

    def ringkas(self) -> dict[str, Any]:
        def r(h: _Hitung) -> dict[str, Any]:
            return {"sesuai": h.ya, "dinilai": h.n,
                    "persen": None if h.rasio is None else round(h.rasio * 100, 1)}

        utama = self.label.rasio
        return {
            "baris": self.baris, "belum_dijawab": self.belum_dijawab,
            "bunyi_pasal_sesuai": r(self.bunyi), "jenis_temuan_sesuai": r(self.label),
            "keduanya_sesuai": r(self.keduanya),
            "per_jenis": {k: r(v) for k, v in sorted(self.per_jenis.items())},
            "per_draf": {k: r(v) for k, v in sorted(self.per_draf.items())},
            "target": TARGET,
            "lulus": None if utama is None else utama >= TARGET,
            "catatan_validator": self.catatan[:40],
        }


def _indeks_kolom(header: list[Any]) -> dict[str, int]:
    low = [str(h or "").strip().lower() for h in header]
    idx: dict[str, int] = {}
    for kunci, awalan in _KOL.items():
        for i, h in enumerate(low):
            if h.startswith(awalan) and (kunci != "jenis" or h == "jenis"):
                idx[kunci] = i
                break
    hilang = {"bunyi", "label"} - idx.keys()
    if hilang:
        raise ValueError(f"kolom penilaian tidak ditemukan: {', '.join(sorted(hilang))}")
    return idx


def nilai_sampling(paths: Iterable[Path]) -> HasilSampling:
    from openpyxl import load_workbook

    h = HasilSampling()
    for path in paths:
        wb = load_workbook(Path(path), read_only=True, data_only=True)
        if SHEET not in wb.sheetnames:
            raise ValueError(f"{path}: sheet '{SHEET}' tidak ada — bukan lembar sampling HERO")
        rows = wb[SHEET].iter_rows(values_only=True)
        idx = _indeks_kolom(list(next(rows, []) or []))
        for row in rows:
            if not row or not any(c not in (None, "") for c in row):
                continue
            g = lambda k: row[idx[k]] if k in idx and idx[k] < len(row) else None  # noqa: E731
            h.baris += 1
            bunyi, label = _jawab(g("bunyi")), _jawab(g("label"))
            if bunyi is None and label is None:
                h.belum_dijawab += 1
            h.bunyi.tambah(bunyi)
            h.label.tambah(label)
            if bunyi is not None and label is not None:
                h.keduanya.tambah(bunyi and label)
            jenis = str(g("jenis") or "—").strip() or "—"
            h.per_jenis.setdefault(jenis, _Hitung()).tambah(label)
            draf = str(g("draf") or "—").strip()[:80] or "—"
            h.per_draf.setdefault(draf, _Hitung()).tambah(label)
            if g("catatan"):
                h.catatan.append(f"{g('pasal') or '?'} ({jenis}): {str(g('catatan')).strip()[:300]}")
        wb.close()
    return h


def laporan_markdown(h: HasilSampling) -> str:
    r = h.ringkas()

    def p(x: dict[str, Any]) -> str:
        return "—" if x["persen"] is None else f"{x['persen']}% ({x['sesuai']}/{x['dinilai']})"

    status = {True: "✅ LULUS", False: "❌ BELUM LULUS", None: "— (belum ada jawaban)"}[r["lulus"]]
    out = [
        "# Validasi Manual DPEA — Sampling Temuan Harmonisasi (M3)", "",
        f"{r['baris']} temuan disampel · {r['belum_dijawab']} belum dijawab "
        "(jawaban kosong/ragu tidak dihitung).", "",
        "| Ukuran | Hasil |", "|---|---:|",
        f"| **Jenis temuan sesuai** (kriteria utama, target ≥ {int(TARGET * 100)}%) | **{p(r['jenis_temuan_sesuai'])}** |",
        f"| Bunyi & nomor pasal pembanding sesuai | {p(r['bunyi_pasal_sesuai'])} |",
        f"| Keduanya sesuai | {p(r['keduanya_sesuai'])} |",
        f"| Status | {status} |", "",
        "| Jenis temuan | Sesuai |", "|---|---:|",
    ]
    out += [f"| {k} | {p(v)} |" for k, v in r["per_jenis"].items()]
    out += ["", "| Draf | Jenis sesuai |", "|---|---:|"]
    out += [f"| {k} | {p(v)} |" for k, v in r["per_draf"].items()]
    if r["catatan_validator"]:
        out += ["", "## Catatan validator", ""] + [f"- {c}" for c in r["catatan_validator"]]
        out += ["", "Catatan yang menyebut konflik/kontradiksi yang terlewat → tambahkan sebagai set "
                "uji berlabel kedua (`hero-harmonisasi` skill: contoh konflik dari DPEA)."]
    return "\n".join(out) + "\n"
