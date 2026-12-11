"""Draft Tanggapan berbasis PoV unit fungsi (URD 3.5, FR-POV-01..05).

Tiga pertanyaan, dijawab deterministik dan masing-masing menunjuk teks penyebabnya:

* **Pasal mana yang berdampak pada unit, dan kenapa?** (FR-POV-05, US-55) — kata kunci topik tugas,
  fungsi, dan keilmuan unit dari profil PoV (``config/pov.yaml``), dengan kutipan tempat ditemukan.
* **Pasal mana yang wajib ditanggapi, dan mana yang belum?** (FR-POV-03, US-53) — checklist dari
  profil: relevansi unit, jenis norma (kewajiban/larangan/…), temuan harmonisasi, ketentuan peralihan.
* **Apa draft tanggapannya?** (FR-POV-04, US-54) — narasi bertemplat per pasal dalam susunan catatan
  dinas yang disepakati (Weekly #10: Kepada Kepala Departemen, Dari Analis Eksekutif, Hal "Tanggapan
  atas …", Tanggal diisi manual). Setiap kalimat lahir dari fakta yang dicantumkan di ``dasar``.

Keluaran berstatus Draft: unit tetap menyunting (FR-POV-06) sebelum diekspor (FR-POV-08).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from hero.harmonisasi.engine import clean_article
from hero.teks import potong_kutipan

VERSION = "tanggapan-pov-v0.1"
CATATAN = ("Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan "
           "disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.")


# ---------------------------------------------------------------------------
# profil PoV (FR-POV-01, FR-POV-07)
# ---------------------------------------------------------------------------

@dataclass
class Topik:
    id: str
    nama: str
    bobot: int
    kata_kunci: list[str]
    dampak: str
    _rx: re.Pattern | None = field(default=None, repr=False, compare=False)

    def pola(self) -> re.Pattern:
        if self._rx is None:
            # Kata utuh, frasa panjang dulu; "siber" tidak boleh cocok di "subsiberan" dsb.
            kata = sorted({k.lower() for k in self.kata_kunci}, key=len, reverse=True)
            self._rx = re.compile(r"\b(" + "|".join(re.escape(k) for k in kata) + r")\b")
        return self._rx


# Susunan Catatan Dinas. Nilai bawaan sengaja generik: repo ini publik, jadi hal yang khas satuan
# kerja (nama jabatan, kode arsip, kalimat dukungan, klausul penutup) diisi di `surat.local.yaml`
# di sebelah pov.yaml — berkas itu tidak di-commit.
TEMPLAT_BAWAAN: dict[str, str] = {
    "kepada": "Kepala Departemen",
    "dari": "Analis Eksekutif",
    "tembusan_kp": "",
    "kalimat_dukungan": "",
    "klausul_penutup": "",
}


@dataclass
class Profil:
    id: str
    nama: str
    unit: str = ""
    tugas: str = ""
    fungsi: list[str] = field(default_factory=list)
    keilmuan: str = ""
    topik: list[Topik] = field(default_factory=list)
    wajib_tanggap: dict[str, Any] = field(default_factory=dict)
    templat: dict[str, str] = field(default_factory=lambda: dict(TEMPLAT_BAWAAN))

    def ringkas(self) -> dict[str, Any]:
        return {"id": self.id, "nama": self.nama, "unit": self.unit, "tugas": self.tugas,
                "fungsi": self.fungsi, "topik": [t.nama for t in self.topik]}


def muat_templat(berkas_pov: str | Path | None) -> dict[str, str]:
    lokal = Path(berkas_pov).with_name("surat.local.yaml") if berkas_pov else None
    isi = (yaml.safe_load(lokal.read_text(encoding="utf-8")) or {}) if lokal and lokal.is_file() else {}
    return {k: str(isi.get(k) or v).strip() for k, v in TEMPLAT_BAWAAN.items()}


def load_profiles(path: str | Path | None = "config/pov.yaml") -> dict[str, Profil]:
    p = Path(path) if path else None
    if p is None or not p.is_file():
        p = Path(__file__).resolve().parents[2] / "config" / "pov.yaml"
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    out: dict[str, Profil] = {}
    templat = muat_templat(p)
    for d in raw.get("profil") or []:
        topik = [Topik(t["id"], t["nama"], int(t.get("bobot", 1)), list(t.get("kata_kunci") or []),
                       t.get("dampak", "")) for t in d.get("topik") or []]
        out[d["id"]] = Profil(d["id"], d["nama"], d.get("unit", ""), d.get("tugas", ""),
                              list(d.get("fungsi") or []), d.get("keilmuan", ""), topik,
                              dict(d.get("wajib_tanggap") or {}), dict(templat))
    if not out:
        raise ValueError(f"tidak ada profil PoV di {p}")
    return out


def pilih_profil(profiles: dict[str, Profil], profil_id: str | None = None) -> Profil:
    if profil_id is None:
        return next(iter(profiles.values()))
    if profil_id not in profiles:
        raise KeyError(f"profil PoV '{profil_id}' tidak dikenal (tersedia: {', '.join(profiles)})")
    return profiles[profil_id]


# ---------------------------------------------------------------------------
# dampak per pasal (FR-POV-05)
# ---------------------------------------------------------------------------

_WS = re.compile(r"\s+")
_DEFINISI = re.compile(r"^\s*(?:\(1\)\s*)?Dalam\s+(?:Peraturan|Surat\s+Edaran)\b.{0,90}?yang\s+dimaksud\s+"
                       r"dengan", re.IGNORECASE)
_PERALIHAN = re.compile(r"\b(?:pada saat .{0,40}mulai berlaku|wajib menyesuaikan|paling lama .{0,40}"
                        r"sejak .{0,40}(?:diundangkan|berlaku)|ketentuan peralihan)\b", re.IGNORECASE)
_BATAS_WAKTU = re.compile(r"\b(?:paling (?:lambat|lama)|dalam jangka waktu)\s+(\d+)\s*(?:\([^)]{1,30}\)\s*)?"
                          r"(hari(?: kerja| kalender)?|bulan|tahun)\b", re.IGNORECASE)


def _cuplik(teks: str, mulai: int, akhir: int, lebar: int = 70) -> str:
    a, b = max(0, mulai - lebar), min(len(teks), akhir + lebar)
    return ("…" if a else "") + teks[a:b].strip() + ("…" if b < len(teks) else "")


@dataclass
class TopikKena:
    id: str
    nama: str
    bobot: int
    kata: list[str]
    bukti: str          # kutipan apa adanya di sekitar kata kunci pertama


def nilai_pasal(teks: str, profil: Profil) -> tuple[int, list[TopikKena]]:
    """Skor relevansi = jumlah bobot topik yang tersentuh (bukan jumlah kemunculan: satu pasal yang
    menyebut "sistem elektronik" lima kali tidak lebih relevan dari yang menyebutnya sekali)."""
    low = _WS.sub(" ", teks or "").lower()
    asli = _WS.sub(" ", teks or "")
    kena: list[TopikKena] = []
    for t in profil.topik:
        hits = list(t.pola().finditer(low))
        if not hits:
            continue
        kata = sorted({h.group(1) for h in hits}, key=lambda k: low.find(k))
        kena.append(TopikKena(t.id, t.nama, t.bobot, kata, _cuplik(asli, hits[0].start(), hits[0].end())))
    kena.sort(key=lambda k: (-k.bobot, k.nama))
    return sum(k.bobot for k in kena), kena


def _tingkat(skor: int) -> str:
    return "tinggi" if skor >= 5 else "sedang" if skor >= 3 else "rendah" if skor >= 1 else "tidak"


def _norma(teks: str) -> list[str]:
    from hero.analysis.structured import classify_unit, split_ayat

    out: list[str] = []
    for _, unit in split_ayat(teks) or [(None, teks)]:
        got = classify_unit(unit)
        if got and got[0] not in out:
            out.append(got[0])
    return out


@dataclass
class PasalTanggapan:
    pasal: str
    halaman: int | None
    kutipan: str
    skor: int
    tingkat: str                                    # tinggi | sedang | rendah | tidak
    topik: list[TopikKena]
    alasan: str                                     # kenapa berdampak — untuk analis
    norma: list[str]
    batas_waktu: list[str] = field(default_factory=list)
    peralihan: bool = False
    definisi: bool = False                          # pasal Ketentuan Umum ("yang dimaksud dengan")
    harmonisasi: dict[str, Any] | None = None       # temuan harmonisasi pasal ini (jenis, pembanding…)
    wajib: bool = False
    dasar_wajib: list[str] = field(default_factory=list)
    status: str = "tidak_wajib"                     # sudah | belum | tidak_wajib
    narasi: str = ""
    uraian: str = ""    # kalimat pasal untuk butir surat
    analisis: str = ""  # tanggapan tanpa kutipan, untuk kolom matriks
    usulan: str = ""
    dasar: list[str] = field(default_factory=list)  # fakta yang melahirkan narasi


def _alasan(profil: Profil, kena: list[TopikKena]) -> str:
    if not kena:
        return f"tidak menyentuh topik tugas, fungsi, atau keilmuan {profil.nama}"
    dampak = {t.id: t.dampak for t in profil.topik}
    bagian = [f"{dampak.get(k.id) or k.nama} (kata kunci: {', '.join(k.kata[:4])})" for k in kena[:3]]
    return "; ".join(bagian)


# ---------------------------------------------------------------------------
# checklist kelengkapan (FR-POV-03)
# ---------------------------------------------------------------------------

def wajib_ditanggapi(p: PasalTanggapan, profil: Profil) -> tuple[bool, list[str]]:
    aturan = profil.wajib_tanggap or {}
    dasar: list[str] = []
    if p.definisi and not aturan.get("definisi", False):
        return False, []          # definisi: ditandai berdampak (cek konsistensi istilah), bukan wajib
    if p.skor >= int(aturan.get("skor_minimal", 3)):
        dasar.append(f"relevansi {profil.nama} {p.tingkat} (skor {p.skor})")
    norma_wajib = set(aturan.get("norma") or [])
    kena_norma = [n for n in p.norma if n in norma_wajib]
    if kena_norma and p.skor >= int(aturan.get("skor_minimal_norma", 1)):
        dasar.append(f"memuat norma {', '.join(kena_norma).lower()} yang menyentuh topik unit")
    jenis = (p.harmonisasi or {}).get("jenis")
    if jenis in set(aturan.get("temuan") or []) and p.skor >= 1:
        dasar.append(f"temuan harmonisasi: {(p.harmonisasi or {}).get('istilah') or jenis}")
    if aturan.get("peralihan", True) and p.peralihan and p.skor >= 1:
        dasar.append("ketentuan peralihan/mulai berlaku — menyangkut kesiapan implementasi")
    return bool(dasar), dasar


def periksa_kelengkapan(pasal: list[PasalTanggapan], sudah: dict[str, str] | None) -> dict[str, Any]:
    """Tandai pasal wajib yang BELUM ditanggapi (FR-POV-03). ``sudah`` = {"Pasal 5": "teks tanggapan"}
    dari draft yang sudah disunting analis; tanggapan kosong/hanya tanda baca dihitung belum."""
    isi = {_kunci(k): v for k, v in (sudah or {}).items() if v and re.search(r"\w{3,}", v)}
    for p in pasal:
        p.status = ("sudah" if _kunci(p.pasal) in isi else "belum") if p.wajib else "tidak_wajib"
    wajib = [p for p in pasal if p.wajib]
    belum = [p.pasal for p in wajib if p.status == "belum"]
    return {"wajib": len(wajib), "sudah": len(wajib) - len(belum), "belum": len(belum),
            "lengkap": not belum, "pasal_belum": belum,
            "keterangan": ("semua pasal wajib sudah ditanggapi" if not belum else
                           f"{len(belum)} dari {len(wajib)} pasal wajib belum ditanggapi: "
                           + ", ".join(belum[:15]) + (" …" if len(belum) > 15 else ""))}


def _kunci(pasal: str) -> str:
    return re.sub(r"^pasal\s+", "", _WS.sub(" ", str(pasal)).strip(), flags=re.IGNORECASE).upper()


# ---------------------------------------------------------------------------
# narasi (FR-POV-04)
# ---------------------------------------------------------------------------

def _ringkas_kutipan(teks: str, n: int = 600) -> str:
    """Kutipan pasal di narasi/matriks. Lihat hero.teks.potong_kutipan (QA 8 Des: 260 terlalu
    pendek dan terpotong di tengah kalimat). Nomor ayat di awal dibuang: narasi sudah menyebutnya."""
    t = re.sub(r"^\(\d+\)\s*", "", _WS.sub(" ", teks).strip())
    return potong_kutipan(t, n).rstrip(" .;:") if len(t) <= n else potong_kutipan(t, n)


_KATA_FUNGSI = {"Dalam", "Setiap", "Apabila", "Jika", "Selain", "Untuk", "Pada", "Ketentuan", "Dengan",
                "Sebelum", "Setelah", "Terhadap", "Sebagaimana", "Hal", "Bagi", "Atas", "Dalam hal"}


def _awal_kecil(s: str) -> str:
    """"Dalam hal …" → "dalam hal …" di tengah kalimat; istilah terdefinisi ("Bank") tetap kapital."""
    kata = s.split(" ", 1)[0] if s else ""
    return s[:1].lower() + s[1:] if kata in _KATA_FUNGSI else s


def _nama_pembanding(h: dict[str, Any]) -> str:
    pb = h.get("pembanding") or {}
    judul = (pb.get("judul") or "").strip()
    nomor = pb.get("key", "") or ""
    nama = nomor.replace("|", " Nomor ", 1).replace("|", " Tahun ") if nomor else ""
    pasal = f"Pasal {pb.get('pasal')}" if pb.get("pasal") else "ketentuan"
    return f"{pasal} {nama}".strip() + (f" tentang {_judul_rapi(judul)}" if judul and nama else "")


_AWALAN_FUNGSI = ("melalui", "secara", "dalam", "pada", "dengan", "untuk", "terkait", "atas",
                  "oleh", "sebagai", "dari", "dan", "atau", "wajib", "dapat", "berupa", "tanpa")


def _istilah_topik(topik: list[TopikKena], maks: int = 5) -> str:
    """Daftar istilah untuk narasi "… antara lain terkait <istilah>".

    Kata kunci profil dipakai mentah, sehingga frasa yang bukan nomina ikut tertulis dan narasinya
    janggal ("antara lain terkait melalui sistem" — temuan QA 8 Des). Kata kunci yang dibuka kata
    fungsi, terlalu pendek, atau berupa singkatan satu kata dibuang; bila semuanya terbuang, nama
    topiknya yang dipakai agar kalimatnya tetap bermakna.
    """
    bersih: list[str] = []
    for kata in dict.fromkeys(k.strip() for t in topik for k in t.kata):
        if not kata or len(kata) < 4 or kata.split(" ", 1)[0].lower() in _AWALAN_FUNGSI:
            continue
        bersih.append(kata)
    if not bersih:
        bersih = [t.nama.lower() for t in topik]
    return ", ".join(bersih[:maks])


def susun_narasi(p: PasalTanggapan, profil: Profil) -> None:
    """Narasi bertemplat; setiap kalimat bersumber dari fakta yang dicatat di ``p.dasar``."""
    # Ayat yang disebut temuan harmonisasi ("ayat (2) ↔ ayat (1) — …") lebih dulu: narasi mengutip
    # tempat perbedaannya; tanpa itu, ayat yang paling menyentuh topik unit.
    disebut = [int(m.group(1)) for d in (p.harmonisasi or {}).get("perbedaan") or []
               for m in [re.match(r"ayat \((\d+)\) ↔", d)] if m]
    if p.definisi:
        istilah = _istilah_topik(p.topik) or "-"
        p.narasi = (f"{p.pasal} memuat definisi istilah yang bersinggungan dengan lingkup {profil.nama}, "
                    f"antara lain terkait {istilah}.")
        p.usulan = ("Kami mengusulkan agar definisi istilah tersebut diselaraskan dengan istilah yang sama "
                    "dalam peraturan lain yang berlaku di bidang teknologi informasi.")
        p.dasar.append("topik PoV: " + "; ".join(f"{t.nama} ← \"{t.bukti}\"" for t in p.topik[:3]))
        p.uraian = p.analisis = p.narasi
        return
    ayat, teks_ayat = _ayat_terkait(p.kutipan, profil, utamakan=disebut[0] if disebut else None)
    sebut = f"{p.pasal} ayat ({ayat})" if ayat else p.pasal
    kal: list[str] = [f"{sebut} mengatur bahwa {_awal_kecil(_ringkas_kutipan(teks_ayat))}."]
    p.dasar.append(f"kutipan {sebut} (hal. {p.halaman or '-'})")
    if p.topik:
        istilah = _istilah_topik(p.topik)
        kal.append(f"Dari sudut pandang {profil.nama}, ketentuan ini {_dampak(profil, p)}, antara lain "
                   f"terkait {istilah}.")
        p.dasar.append("topik PoV: " + "; ".join(f"{t.nama} ← \"{t.bukti}\"" for t in p.topik[:3]))
    h = p.harmonisasi or {}
    jenis = h.get("jenis")
    beda = "; ".join(h.get("perbedaan") or [])
    if jenis == "konflik":
        kal.append(f"Ketentuan tersebut berbeda dengan {_nama_pembanding(h)} yang masih berlaku"
                   + (f" ({beda})" if beda else "") + ".")
        p.usulan = (f"Kami mengusulkan agar ketentuan ini diselaraskan dengan {_nama_pembanding(h)}, "
                    "atau hubungan keduanya dinyatakan secara tegas (mengubah atau mencabut) agar tidak "
                    "terdapat dua ketentuan berbeda yang berlaku bersamaan.")
    elif jenis == "duplikasi":
        kal.append(f"Substansinya hampir sama dengan {_nama_pembanding(h)}.")
        p.usulan = (f"Kami mengusulkan agar ketentuan ini cukup merujuk {_nama_pembanding(h)} untuk "
                    "menghindari pengaturan ganda.")
    elif jenis == "menggantikan":
        kal.append(f"Ketentuan ini menggantikan {_nama_pembanding(h)}" + (f" ({beda})" if beda else "") + ".")
        if beda:   # tanpa perbedaan konkret, usulan peralihan hanya akan berulang di setiap pasal
            p.usulan = (f"Mengingat terdapat perubahan ketentuan ({beda}), kami mengusulkan agar tersedia "
                        "ketentuan peralihan yang memadai bagi sistem dan layanan yang telah berjalan "
                        "berdasarkan ketentuan sebelumnya.")
    elif jenis == "memperjelas":
        kal.append(f"Ketentuan ini selaras dengan dan melengkapi {_nama_pembanding(h)}.")
    elif jenis == "pasal_baru":
        kal.append("Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di "
                   "Knowledge Base.")
    if jenis:
        p.dasar.append(f"harmonisasi: {h.get('istilah') or jenis} — {h.get('alasan', '')[:160]}")
    if not p.usulan:
        if p.batas_waktu and ("Kewajiban" in p.norma or "Pelaporan" in p.norma):
            p.usulan = (f"Mengingat ketentuan ini menetapkan jangka waktu ({', '.join(p.batas_waktu)}), "
                        "kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem "
                        "dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.")
            p.dasar.append(f"batas waktu: {', '.join(p.batas_waktu)}")
        elif p.peralihan:
            p.usulan = ("Kami mengusulkan agar masa penyesuaian memperhitungkan waktu pengembangan dan "
                        "pengujian sistem yang diperlukan.")
        elif "Larangan" in p.norma:
            p.usulan = ("Kami mengusulkan agar cakupan larangan ini dirumuskan secara jelas, termasuk "
                        "pengecualian yang diperlukan bagi kebutuhan operasional sistem.")
        elif "Kewajiban" in p.norma or "Pelaporan" in p.norma:
            p.usulan = ("Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara "
                        "jelas sehingga dapat diterapkan dan diawasi secara konsisten.")
        else:
            p.usulan = ("Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi "
                        "perhatian dalam pengawasan.")
    p.narasi = " ".join(kal)
    inti = [k for k in kal[1:] if not k.startswith("Dari sudut pandang")]
    p.uraian = " ".join([f"Pada {sebut} disebutkan bahwa {_awal_kecil(_ringkas_kutipan(teks_ayat, 300))}.", *inti])
    p.analisis = " ".join(kal[1:]) or p.uraian


def _ayat_terkait(teks: str, profil: Profil, utamakan: int | None = None) -> tuple[int | None, str]:
    """Ayat yang paling menyentuh topik unit — narasi menunjuk ayat itu, bukan seluruh pasal."""
    from hero.analysis.structured import split_ayat

    units = [(n, t) for n, t in (split_ayat(teks) or []) if t and t.strip()]
    if len(units) < 2:
        return None, teks
    for n, t in units:
        if utamakan is not None and n == utamakan:
            return n, t
    skor = [(nilai_pasal(t, profil)[0], -i, n, t) for i, (n, t) in enumerate(units)]
    best = max(skor)
    return (best[2], best[3]) if best[0] > 0 else (units[0][0], units[0][1])


_KECIL = {"oleh", "dan", "atau", "di", "ke", "dari", "yang", "untuk", "pada", "dalam", "bagi", "serta",
          "terhadap", "tentang", "atas", "dengan", "melalui", "sebagai", "termasuk", "berupa"}


def _judul_rapi(judul: str) -> str:
    kata = judul.lower().split()
    return " ".join(w if (i and w in _KECIL) else (
        w.upper() if w.strip("(),.") in {"ti", "ojk", "bpr", "bprs", "pojk", "seojk", "uus", "lpe"}
        else w.capitalize()) for i, w in enumerate(kata))


def _dampak(profil: Profil, p: PasalTanggapan) -> str:
    dampak = {t.id: t.dampak for t in profil.topik}
    bagian = list(dict.fromkeys(dampak.get(t.id) or t.nama for t in p.topik[:2]))
    return " serta ".join(bagian)


# ---------------------------------------------------------------------------
# rakit laporan
# ---------------------------------------------------------------------------

@dataclass
class LaporanTanggapan:
    versi: str
    profil: dict[str, Any]
    draft: dict[str, Any]
    surat: dict[str, Any]
    pasal_berdampak: list[PasalTanggapan]
    kelengkapan: dict[str, Any]
    ringkasan: dict[str, Any]
    catatan: str = CATATAN

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_ISTILAH = {"konflik": "Kontradiktif", "duplikasi": "Tumpang Tindih", "memperjelas": "Selaras / Melengkapi",
            "menggantikan": "Menggantikan", "pasal_baru": "Pasal Baru"}


def _temuan_per_pasal(harmonisasi: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for t in (harmonisasi or {}).get("temuan") or []:
        k = _kunci(t.get("pasal_draft") or "")
        if k and k not in out:
            out[k] = {"jenis": t.get("jenis"), "istilah": _ISTILAH.get(t.get("jenis"), t.get("jenis")),
                      "alasan": t.get("alasan") or "", "perbedaan": t.get("perbedaan") or [],
                      "pembanding": t.get("pembanding"), "keyakinan": t.get("keyakinan")}
    return out


def rapikan_judul(judul: str) -> str:
    """"… tentang PERUBAHAN ATAS … KRIPTO PERUBAHAN ATAS … KRIPTO" → satu perihal, huruf judul.

    Katalog menyusun judul dari kolom judul + perihal; bila keduanya memuat perihal yang sama,
    perihal tertulis dua kali, dan teks sumber JDIH ditulis kapital semua."""
    t = _WS.sub(" ", judul or "").strip()
    m = re.match(r"(.*?\btentang\s+)(.*)$", t, re.IGNORECASE | re.DOTALL)
    awal, perihal = (m.group(1), m.group(2)) if m else ("", t)
    kata = perihal.split()
    for n in range(len(kata) // 2, 2, -1):       # potongan berulang terpanjang di ekor perihal
        if [w.upper() for w in kata[-2 * n:-n]] == [w.upper() for w in kata[-n:]]:
            kata = kata[:-n]
            break
    perihal = " ".join(kata)
    huruf = [c for c in perihal if c.isalpha()]
    if huruf and sum(c.isupper() for c in huruf) / len(huruf) > 0.8:
        perihal = _judul_rapi(perihal)
    return (awal + perihal).strip()


def _perihal(judul: str) -> str:
    m = re.search(r"\btentang\b\s+(.*)", judul or "", re.IGNORECASE | re.DOTALL)
    return _WS.sub(" ", m.group(1) if m else (judul or "")).strip()


def susun_tanggapan(judul: str, articles: list[dict[str, Any]], profil: Profil,
                    harmonisasi: dict[str, Any] | None = None, sudah: dict[str, str] | None = None,
                    *, sertakan_tidak_berdampak: bool = False) -> LaporanTanggapan:
    """Draft tanggapan atas satu draft peraturan dari sudut pandang ``profil``.

    ``articles``     pasal draft: [{"number", "text", "page"}] (sama dengan masukan harmonisasi)
    ``harmonisasi``  ``Report.to_dict()`` dari harmonisasi draft yang sama (opsional) — temuan
                     kontradiktif/tumpang tindih/menggantikan ikut masuk narasi dan checklist.
    ``sudah``        tanggapan yang sudah ditulis analis per pasal, untuk pemeriksaan kelengkapan.
    """
    judul = rapikan_judul(judul)
    temuan = _temuan_per_pasal(harmonisasi)
    seen: set[str] = set()
    hasil: list[PasalTanggapan] = []
    for a in articles:
        nomor = str(a.get("number") or "").strip()
        # Judul "Bagian …"/"BAB …" yang menempel di ekor pasal ikut tercetak di kutipan bila tak dibuang.
        teks = clean_article(a.get("text") or "")
        if not nomor or len(teks) < 30 or nomor.upper() in seen:
            continue
        seen.add(nomor.upper())
        label = nomor if nomor.lower().startswith(("pasal", "diktum", "bagian", "angka")) else f"Pasal {nomor}"
        skor, kena = nilai_pasal(teks, profil)
        p = PasalTanggapan(label, a.get("page"), teks, skor, _tingkat(skor), kena, _alasan(profil, kena),
                           _norma(teks),
                           batas_waktu=[f"{m.group(1)} {m.group(2)}" for m in _BATAS_WAKTU.finditer(teks)][:3],
                           peralihan=bool(_PERALIHAN.search(teks)),
                           definisi=bool(_DEFINISI.match(teks)),
                           harmonisasi=temuan.get(_kunci(label)))
        p.wajib, p.dasar_wajib = wajib_ditanggapi(p, profil)
        hasil.append(p)
    for p in hasil:
        if p.wajib or p.skor > 0:
            susun_narasi(p, profil)
    kelengkapan = periksa_kelengkapan(hasil, sudah)
    berdampak = [p for p in hasil if p.skor > 0 or p.wajib or sertakan_tidak_berdampak]
    per_tingkat = {t: sum(p.tingkat == t for p in hasil) for t in ("tinggi", "sedang", "rendah", "tidak")}
    perihal = _perihal(judul)
    surat = _surat(judul, perihal, profil, [p for p in hasil if p.wajib], harmonisasi, berdampak,
                   pokok_pengaturan(articles))
    ringkasan = {"pasal_draft": len(hasil), "pasal_berdampak": len(berdampak),
                 "per_tingkat": per_tingkat, "wajib_ditanggapi": kelengkapan["wajib"],
                 "dengan_temuan_harmonisasi": sum(1 for p in hasil if p.harmonisasi),
                 "topik_terbanyak": _topik_terbanyak(hasil)}
    return LaporanTanggapan(VERSION, profil.ringkas(), {"judul": judul, "perihal": perihal,
                                                         "pasal": len(hasil)},
                            surat, berdampak, kelengkapan, ringkasan)


def _topik_terbanyak(hasil: list[PasalTanggapan]) -> list[dict[str, Any]]:
    hitung: dict[str, int] = {}
    for p in hasil:
        for t in p.topik:
            hitung[t.nama] = hitung.get(t.nama, 0) + 1
    return [{"topik": k, "pasal": v} for k, v in sorted(hitung.items(), key=lambda x: -x[1])[:5]]


def _baris_matriks(daftar: list[PasalTanggapan]) -> list[dict[str, Any]]:
    """Baris lampiran matriks: satu baris per pasal berdampak (bukan hanya yang wajib ditanggapi)."""
    baris = []
    for p in daftar:
        h = p.harmonisasi or {}
        baris.append({
            "pasal": p.pasal, "halaman": p.halaman, "tingkat": p.tingkat,
            "batang_tubuh": potong_kutipan(p.kutipan, 1500), "penjelasan": "",
            "tanggapan": p.analisis or p.alasan,
            "pembahasan": p.narasi or _ringkas_kutipan(p.kutipan),
            "temuan": h.get("istilah"),
            # "Pasal Baru" tidak punya pembanding; tanpa cek ini selnya berbunyi "Pasal Baru — ketentuan".
            "pembanding": _nama_pembanding(h) if (h.get("pembanding") or {}).get("key") else None,
            "usulan": p.usulan, "wajib": bool(p.wajib), "dasar": p.dasar,
        })
    return baris


_BAB = re.compile(r"\bBAB\s+([IVXLC]+)\s+([A-Z][A-Z0-9 ,/()\-]{3,90}?)(?=\s+(?:Bagian|Paragraf|Pasal|BAB)\b|\s*$)")


def pokok_pengaturan(articles: list[dict[str, Any]]) -> list[str]:
    """Judul BAB draft untuk butir "hal-hal yang diatur": dari kolom `bab` ("BAB II — Judul") bila ada.
    Bila tidak, dari judul BAB yang tertinggal di ekor pasal sebelumnya (BAB I dipulihkan dari pasal
    definisi karena tidak punya pasal sebelumnya)."""
    dari_kolom = [str(a.get("bab") or "").split("—", 1) for a in articles]
    judul_bab = list(dict.fromkeys(b[1].strip() for b in dari_kolom if len(b) == 2 and b[1].strip()))
    if judul_bab:
        return judul_bab
    bab: dict[str, str] = {}
    for a in articles:
        for m in _BAB.finditer(_WS.sub(" ", a.get("text") or "")):
            bab.setdefault(m.group(1), _judul_rapi(m.group(2).strip().title()))
    if bab and "I" not in bab and any(_DEFINISI.match(_WS.sub(" ", a.get("text") or "").strip())
                                      for a in articles[:1]):
        bab = {"I": "Ketentuan Umum", **bab}
    return list(bab.values())


def _deret(nama: list[str]) -> str:
    return nama[0] if len(nama) == 1 else ", ".join(nama[:-1]) + " dan " + nama[-1]


def _butir_pasal(wajib: list[PasalTanggapan]) -> list[dict[str, Any]]:
    """Butir tanggapan per pasal. Pasal tanpa temuan harmonisasi yang usulannya sama digabung jadi satu
    butir; `anggota` menyimpan versi per pasal agar tanggapan analis tetap bisa dipasang satu-satu."""
    def satu(p: PasalTanggapan) -> dict[str, Any]:
        return {"pasal": p.pasal, "halaman": p.halaman, "uraian": p.uraian, "narasi": p.narasi,
                "usulan": p.usulan, "temuan": (p.harmonisasi or {}).get("istilah"), "dasar": p.dasar}

    kelompok: dict[str, list[PasalTanggapan]] = {}
    for p in wajib:
        tersendiri = (p.harmonisasi or {}).get("jenis") in ("konflik", "duplikasi", "menggantikan")
        kelompok.setdefault(p.pasal if tersendiri else p.usulan, []).append(p)
    hasil = []
    for anggota in kelompok.values():
        if len(anggota) == 1:
            hasil.append(satu(anggota[0]))
            continue
        nama = [p.pasal for p in anggota]
        topik = list({t.id: t for p in anggota for t in p.topik}.values())
        hasil.append({"pasal": ", ".join(nama), "halaman": anggota[0].halaman,
                      "uraian": f"Pada {_deret(nama)} diatur ketentuan terkait "
                                f"{_istilah_topik(topik) or 'lingkup tugas unit'}.",
                      "narasi": "", "usulan": anggota[0].usulan, "temuan": None, "dasar": [],
                      "anggota": [satu(p) for p in anggota]})
    return hasil


def _surat(judul: str, perihal: str, profil: Profil, wajib: list[PasalTanggapan],
           harmonisasi: dict[str, Any] | None, berdampak: list[PasalTanggapan],
           pokok_diatur: list[str]) -> dict[str, Any]:
    """Catatan Dinas usulan tanggapan, mengikuti pola contoh keluaran mitra: pembuka merujuk nota dinas
    peminta, latar belakang, hal-hal yang diatur, usulan tanggapan, persetujuan, lalu lampiran matriks.
    Bagian dalam kurung siku tidak ada di draft dan diisi analis."""
    nama = judul.strip()
    t = profil.templat
    pengirim = "[satuan kerja pengirim]"
    akhir: list[str] = []
    for r in (harmonisasi or {}).get("rujukan") or []:
        if r.get("status") == "dicabut" and r.get("relasi") == "dirujuk":
            akhir.append(f"Rancangan merujuk {str(r.get('key', '')).replace('|', ' ')} yang telah dicabut; "
                         "kami mengusulkan rujukan disesuaikan dengan peraturan penggantinya.")
    if t["klausul_penutup"]:
        akhir.append(t["klausul_penutup"])
    pokok = _butir_pasal(wajib)
    isi_usulan = ("Berdasarkan reviu yang telah dilakukan atas rancangan dimaksud, "
                  + ("kami mengusulkan tanggapan sebagai berikut:" if pokok else
                     f"tidak terdapat catatan khusus dari sudut pandang {profil.nama}."))
    baris = _baris_matriks(berdampak)
    butir: list[dict[str, Any]] = [
        {"judul": "Latar Belakang",
         "isi": f"Melalui nota dinas dimaksud, {pengirim} menyampaikan {nama} untuk mendapatkan tanggapan."},
        {"judul": "Pokok Pengaturan",
         "isi": "Adapun hal-hal yang diatur pada rancangan dimaksud adalah sebagai berikut:",
         "rincian": pokok_diatur or ["[pokok pengaturan diisi analis]"]},
        {"judul": "Usulan Tanggapan", "isi": isi_usulan, "pasal": pokok, "tampil": "surat",
         "awal": [t["kalimat_dukungan"]] if t["kalimat_dukungan"] else [], "akhir": akhir,
         "paragraf_penutup": "Detail tanggapan sebagaimana matriks terlampir." if baris else ""},
        {"judul": "Persetujuan",
         "isi": "Apabila Bapak/Ibu sependapat, terlampir kami sampaikan konsep Nota Dinas Bapak/Ibu "
                "untuk dapat ditandatangani."},
    ]
    return {
        "gaya": "catatan_dinas",
        "kepada": t["kepada"],
        "dari": t["dari"],
        "tembusan_kp": t["tembusan_kp"],
        "hal": f"Usulan Tanggapan atas {nama}",
        "tanggal": "(diisi manual)",
        "pembuka": (f"Sehubungan dengan nota dinas {pengirim} nomor [nomor ND] tanggal [tanggal ND] hal "
                    f"Permintaan Tanggapan atas {nama}, dapat kami sampaikan hal-hal sebagai berikut:"),
        "butir": [{"nomor": i, **b} for i, b in enumerate(butir, 1)],
        "penutup": ("Demikian yang dapat kami sampaikan. Mohon persetujuan dan arahan Bapak/Ibu "
                    "selanjutnya. Atas perhatian dan persetujuan Bapak/Ibu, kami ucapkan terima kasih."),
        "lampiran": {"judul": "Matriks Tanggapan", "bentuk": "batang_tubuh",
                     "kolom": ["Batang Tubuh", "Penjelasan", "Tanggapan", "Usulan Perubahan"],
                     "baris": baris},
    }


def render_markdown(lap: LaporanTanggapan, maks_pasal: int | None = None) -> str:
    """Draft tanggapan berformat catatan dinas (untuk ditelaah/disalin analis; ekspor resmi di backend)."""
    s = lap.surat
    out = [f"**Yth.** : {s['kepada']}  ", f"**Dari** : {s['dari']}  ", f"**Hal** : {s['hal']}  ",
           f"**Tanggal** : {s['tanggal']}", "", s["pembuka"], ""]
    for b in s["butir"]:
        out.append(f"{b['nomor']}. {b['isi']}")
        pasal = b.get("pasal") or []
        potong = pasal[:maks_pasal] if maks_pasal else pasal
        isi = [*(b.get("awal") or []), *(b.get("rincian") or []),
               *(f"{p['uraian']} {p['usulan']}" for p in potong)]
        if maks_pasal and len(pasal) > maks_pasal:
            isi.append(f"… {len(pasal) - maks_pasal} butir pasal lain (lihat keluaran JSON).")
        isi += b.get("akhir") or []
        out += [f"   {chr(ord('a') + i) if i < 26 else i + 1}. {x}" for i, x in enumerate(isi)]
        if b.get("paragraf_penutup"):
            out.append(f"   {b['paragraf_penutup']}")
        out.append("")
    lampiran = s.get("lampiran") or {}
    baris = lampiran.get("baris") or []
    if baris:
        out += [f"**Lampiran — {lampiran['judul']}**", "", "| " + " | ".join(lampiran["kolom"]) + " |",
                "|" + " --- |" * len(lampiran["kolom"])]
        for r in baris[:maks_pasal] if maks_pasal else baris:
            sel = [f"{r['pasal']}: {_ringkas_kutipan(r['batang_tubuh'], 300)}", r.get("penjelasan") or "—",
                   r.get("tanggapan") or "—", r.get("usulan") or "—"]
            out.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in sel) + " |")
        if maks_pasal and len(baris) > maks_pasal:
            out.append(f"| … {len(baris) - maks_pasal} pasal lain | | | |")
        out.append("")
    out += [s["penutup"], "", f"> {lap.catatan}", "",
            f"Kelengkapan: {lap.kelengkapan['keterangan']}. Pasal berdampak: "
            f"{lap.ringkasan['pasal_berdampak']} dari {lap.ringkasan['pasal_draft']} "
            f"(tinggi {lap.ringkasan['per_tingkat']['tinggi']}, sedang {lap.ringkasan['per_tingkat']['sedang']}, "
            f"rendah {lap.ringkasan['per_tingkat']['rendah']})."]
    return "\n".join(out)
