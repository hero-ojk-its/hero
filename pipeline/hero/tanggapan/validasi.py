"""Lembar validasi pilot user untuk Tanggapan PoV (M4, #29; US-54/55, #78/#79).

Masalah yang dijawab
--------------------
"Pasal berdampak" dan "wajib ditanggapi" ditentukan dari kata kunci topik di
``config/pov.yaml`` yang masih DRAF. Kriteria M4 meminta template "tervalidasi
pilot user". Tanpa lembar terstruktur, validasi akan berupa kesan ("kebanyakan
sudah pas") yang tidak bisa dipakai untuk menyetel bobot dan ambang.

Rancangan
---------
* **Buta.** Sheet ``Penilaian`` hanya berisi pasal dan kutipannya. Pilot user
  menilai tanpa melihat penilaian sistem, karena label yang terlihat menggiring
  jawaban. Penilaian sistem ada di sheet ``Kunci`` (tersembunyi).
* **Recall bisa diukur.** Lembar memuat SEMUA pasal yang sistem tandai, ditambah
  sampel acak pasal yang TIDAK ditandai. Proporsi "berdampak" pada sampel itu,
  dikali jumlah pasal tak ditandai, memperkirakan pasal yang terlewat.
* Urutan baris diacak dengan ``seed`` tetap supaya bisa direproduksi.

``nilai_lembar`` membaca satu atau beberapa lembar yang sudah diisi, lalu
menghitung presisi per tingkat, perkiraan recall, kesepakatan "wajib
ditanggapi", serta topik yang paling sering salah, sebagai bahan penyetelan
``pov.yaml``.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from hero.tanggapan.pov import LaporanTanggapan

SHEET_NILAI = "Penilaian"
SHEET_KUNCI = "Kunci"
SHEET_PETUNJUK = "Petunjuk"
PILIHAN = ("Ya", "Tidak", "Ragu")
_KONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

KOLOM_NILAI = ["No", "Pasal", "Halaman", "Kutipan pasal",
               "Berdampak bagi unit? (Ya/Tidak/Ragu)", "Wajib ditanggapi? (Ya/Tidak/Ragu)",
               "Catatan pilot user"]
KOLOM_KUNCI = ["No", "Pasal", "Tingkat sistem", "Skor", "Wajib sistem", "Topik", "Alasan sistem",
               "Temuan harmonisasi", "Kelompok"]


def _aman(v: Any, n: int = 3000) -> Any:
    """Teks sel: tanpa karakter kontrol, tidak ditafsirkan sebagai rumus Excel."""
    if not isinstance(v, str):
        return v
    v = _KONTROL.sub("", v)[:n]
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


@dataclass
class RencanaLembar:
    judul: str
    profil: str
    baris: list[dict[str, Any]]
    tidak_ditandai_total: int
    tidak_ditandai_sampel: int
    seed: int


def susun_rencana(lap: LaporanTanggapan, *, sampel_tidak: int = 10, seed: int = 42) -> RencanaLembar:
    """``lap`` harus disusun dengan ``sertakan_tidak_berdampak=True`` agar pasal tak
    ditandai ikut tersedia untuk disampel."""
    ditandai = [p for p in lap.pasal_berdampak if p.skor > 0 or p.wajib]
    tidak = [p for p in lap.pasal_berdampak if not (p.skor > 0 or p.wajib)]
    rng = random.Random(seed)
    sampel = rng.sample(tidak, min(sampel_tidak, len(tidak)))
    semua = [(p, "ditandai") for p in ditandai] + [(p, "sampel_tak_ditandai") for p in sampel]
    rng.shuffle(semua)
    baris = []
    for i, (p, kelompok) in enumerate(semua, 1):
        h = p.harmonisasi or {}
        baris.append({
            "no": i, "pasal": p.pasal, "halaman": p.halaman, "kutipan": p.kutipan,
            "tingkat": p.tingkat, "skor": p.skor, "wajib": "Ya" if p.wajib else "Tidak",
            "topik": ", ".join(t.nama for t in p.topik), "alasan": p.alasan,
            "harmonisasi": h.get("istilah") or "", "kelompok": kelompok,
        })
    return RencanaLembar(lap.draft.get("judul") or "", lap.profil.get("nama") or "", baris,
                         len(tidak), len(sampel), seed)


def tulis_lembar(r: RencanaLembar, path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NILAI
    ws.append(KOLOM_NILAI)
    for b in r.baris:
        ws.append([b["no"], _aman(b["pasal"]), b["halaman"], _aman(b["kutipan"]), None, None, None])
    isi = PatternFill("solid", fgColor="FFF4CC")
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in ws.iter_rows(min_row=2):
        row[3].alignment = Alignment(wrap_text=True, vertical="top")
        for c in row[4:7]:
            c.fill = isi
    for col, w in zip("ABCDEFG", (5, 14, 9, 90, 18, 18, 40)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    if r.baris:
        dv = DataValidation(type="list", formula1='"' + ",".join(PILIHAN) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"E2:F{len(r.baris) + 1}")

    kunci = wb.create_sheet(SHEET_KUNCI)
    kunci.append(KOLOM_KUNCI)
    for b in r.baris:
        kunci.append([b["no"], _aman(b["pasal"]), b["tingkat"], b["skor"], b["wajib"], _aman(b["topik"]),
                      _aman(b["alasan"]), _aman(b["harmonisasi"]), b["kelompok"]])
    kunci.append([])
    kunci.append(["meta", "tidak_ditandai_total", r.tidak_ditandai_total])
    kunci.append(["meta", "tidak_ditandai_sampel", r.tidak_ditandai_sampel])
    kunci.append(["meta", "seed", r.seed])
    kunci.append(["meta", "judul", _aman(r.judul)])
    kunci.append(["meta", "profil", _aman(r.profil)])
    kunci.sheet_state = "hidden"

    pet = wb.create_sheet(SHEET_PETUNJUK)
    for line in (
        f"Lembar validasi Draft Tanggapan PoV — {r.profil}",
        f"Draft: {r.judul}",
        f"Dibuat {datetime.now():%d %B %Y %H:%M}. DRAFT / REKOMENDASI — dokumen internal, jangan dibagikan "
        "di luar kanal yang disetujui.",
        "",
        "Cara mengisi (sheet 'Penilaian'):",
        "1. Baca kutipan pasal. Penilaian sistem sengaja disembunyikan agar penilaian Anda tidak terpengaruh.",
        "2. Kolom E — apakah pasal ini berdampak pada tugas/fungsi unit Anda? Ya / Tidak / Ragu.",
        "3. Kolom F — apakah pasal ini WAJIB diberi tanggapan dalam surat tanggapan unit? Ya / Tidak / Ragu.",
        "4. Kolom G — opsional: alasan, istilah/kata kunci yang seharusnya dikenali, atau topik yang hilang.",
        "Lembar ini memuat semua pasal yang ditandai sistem ditambah sampel acak pasal yang tidak ditandai,",
        "sehingga pasal yang terlewat oleh sistem juga dapat diukur.",
    ):
        pet.append([_aman(line)])
    pet.column_dimensions["A"].width = 120
    wb.move_sheet(pet, offset=-2)
    wb.active = 0

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


# ---------------------------------------------------------------------------
# penilaian
# ---------------------------------------------------------------------------

def _jawab(v: Any) -> str | None:
    s = str(v or "").strip().lower()
    if s in ("ya", "y", "yes", "1", "true"):
        return "Ya"
    if s in ("tidak", "t", "no", "n", "0", "false"):
        return "Tidak"
    return None                       # kosong / ragu → tidak dihitung


@dataclass
class HasilNilai:
    lembar: int = 0
    dinilai: int = 0
    ditandai_dinilai: int = 0
    tp: int = 0                       # sistem tandai & pilot "berdampak"
    fp: int = 0
    sampel_dinilai: int = 0
    sampel_ya: int = 0
    perkiraan_terlewat: float = 0.0
    per_tingkat: dict[str, dict[str, int]] = field(default_factory=dict)
    wajib: dict[str, int] = field(default_factory=lambda: {"tp": 0, "fp": 0, "fn": 0, "tn": 0})
    topik_salah: dict[str, int] = field(default_factory=dict)
    catatan: list[str] = field(default_factory=list)

    def ringkas(self) -> dict[str, Any]:
        presisi = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        recall = self.tp / (self.tp + self.perkiraan_terlewat) if self.tp + self.perkiraan_terlewat else None
        w = self.wajib
        pw = w["tp"] / (w["tp"] + w["fp"]) if w["tp"] + w["fp"] else None
        rw = w["tp"] / (w["tp"] + w["fn"]) if w["tp"] + w["fn"] else None
        return {
            "lembar": self.lembar, "pasal_dinilai": self.dinilai,
            "presisi_berdampak": presisi, "perkiraan_recall_berdampak": recall,
            "perkiraan_pasal_terlewat": round(self.perkiraan_terlewat, 1),
            "presisi_per_tingkat": {k: (round(v["ya"] / v["n"], 3) if v["n"] else None)
                                    for k, v in self.per_tingkat.items()},
            "n_per_tingkat": {k: v["n"] for k, v in self.per_tingkat.items()},
            "wajib": {"presisi": pw, "recall": rw, **w},
            "topik_paling_sering_salah": sorted(self.topik_salah.items(), key=lambda x: -x[1])[:8],
            "catatan_pilot": self.catatan[:30],
        }


def _baca(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    if SHEET_NILAI not in wb.sheetnames or SHEET_KUNCI not in wb.sheetnames:
        raise ValueError(f"{path}: bukan lembar validasi PoV (sheet {SHEET_NILAI}/{SHEET_KUNCI} tidak ada)")
    nilai = {r[0]: r for r in wb[SHEET_NILAI].iter_rows(min_row=2, values_only=True) if r and r[0]}
    baris, meta = [], {}
    for r in wb[SHEET_KUNCI].iter_rows(min_row=2, values_only=True):
        if not r or r[0] is None:
            continue
        if r[0] == "meta":
            meta[r[1]] = r[2]
            continue
        n = nilai.get(r[0])
        if n is None:
            continue
        baris.append({"no": r[0], "pasal": r[1], "tingkat": r[2], "wajib_sistem": r[4] == "Ya",
                      "topik": r[5] or "", "kelompok": r[8],
                      "berdampak": _jawab(n[4]), "wajib": _jawab(n[5]), "catatan": n[6]})
    return baris, meta


def nilai_lembar(paths: Iterable[Path]) -> HasilNilai:
    h = HasilNilai()
    for path in paths:
        baris, meta = _baca(Path(path))
        h.lembar += 1
        n_sampel = 0
        ya_sampel = 0
        for b in baris:
            if b["catatan"]:
                h.catatan.append(f"{Path(path).name} · {b['pasal']}: {b['catatan']}")
            if b["berdampak"] is None:
                continue
            h.dinilai += 1
            ya = b["berdampak"] == "Ya"
            if b["kelompok"] == "ditandai":
                h.ditandai_dinilai += 1
                t = h.per_tingkat.setdefault(b["tingkat"], {"n": 0, "ya": 0})
                t["n"] += 1
                t["ya"] += ya
                if ya:
                    h.tp += 1
                else:
                    h.fp += 1
                    for nama in filter(None, (s.strip() for s in b["topik"].split(","))):
                        h.topik_salah[nama] = h.topik_salah.get(nama, 0) + 1
            else:
                n_sampel += 1
                ya_sampel += ya
            if b["wajib"] is not None:
                pilot_ya = b["wajib"] == "Ya"
                if b["wajib_sistem"] and pilot_ya:
                    h.wajib["tp"] += 1
                elif b["wajib_sistem"]:
                    h.wajib["fp"] += 1
                elif pilot_ya:
                    h.wajib["fn"] += 1
                else:
                    h.wajib["tn"] += 1
        h.sampel_dinilai += n_sampel
        h.sampel_ya += ya_sampel
        total_tidak = int(meta.get("tidak_ditandai_total") or 0)
        if n_sampel:
            h.perkiraan_terlewat += ya_sampel / n_sampel * total_tidak
    return h


def laporan_markdown(h: HasilNilai) -> str:
    r = h.ringkas()

    def pct(v):
        return "—" if v is None else f"{v * 100:.1f}%"

    out = [
        "# Validasi pilot user — Draft Tanggapan PoV",
        "",
        f"{r['lembar']} lembar · {r['pasal_dinilai']} pasal dinilai (jawaban Ragu/kosong tidak dihitung).",
        "",
        "| Ukuran | Nilai |", "|---|---:|",
        f"| Presisi \"pasal berdampak\" | {pct(r['presisi_berdampak'])} |",
        f"| Perkiraan recall \"pasal berdampak\" | {pct(r['perkiraan_recall_berdampak'])} |",
        f"| Perkiraan pasal berdampak yang terlewat | {r['perkiraan_pasal_terlewat']} |",
        f"| Presisi \"wajib ditanggapi\" | {pct(r['wajib']['presisi'])} |",
        f"| Recall \"wajib ditanggapi\" | {pct(r['wajib']['recall'])} |",
        "",
        "| Tingkat sistem | n | Presisi |", "|---|---:|---:|",
    ]
    for t in ("tinggi", "sedang", "rendah", "tidak"):
        if t in r["n_per_tingkat"]:
            out.append(f"| {t} | {r['n_per_tingkat'][t]} | {pct(r['presisi_per_tingkat'][t])} |")
    if r["topik_paling_sering_salah"]:
        out += ["", "Topik yang paling sering menandai pasal yang menurut pilot tidak berdampak "
                "(kandidat penyetelan kata kunci/bobot di `config/pov.yaml`):", ""]
        out += [f"- {n} — {c}×" for n, c in r["topik_paling_sering_salah"]]
    if r["catatan_pilot"]:
        out += ["", "Catatan pilot user:", ""] + [f"- {c}" for c in r["catatan_pilot"]]
    return "\n".join(out) + "\n"
