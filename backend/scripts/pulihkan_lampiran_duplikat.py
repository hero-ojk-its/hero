"""
scripts/pulihkan_lampiran_duplikat.py
Pulihkan Abstrak/FAQ/Lampiran yang terlanjur dinonaktifkan sebagai "duplikat identitas" (Temuan UAT No 36,
staging 5 Des 2026: kelompok #355 POJK 20/2025, #1541 SEOJK 9/SEOJK.03/2015).

BISA DIJALANKAN SEBELUM PR INI DI-DEPLOY: skrip hanya mengimpor modul app.* yang sudah ada di main 791b76b
(dijaga tes `test_l11_impor_skrip_hanya_modul_lama`), jadi boleh disalin ke container backend yang sedang berjalan.
Logika label lampiran disalin ke sini, bukan diimpor dari kode baru.

Sebelum perbaikan, abstrak/FAQ/lampiran yang ditarik ke KB mendapat kunci identitas induknya, lalu cek duplikat
identitas menonaktifkan semuanya kecuali satu. Skrip ini menyusun rencana per KELOMPOK (kelompok = dokumen pemenang,
dinamai dengan id pemenang, + dokumen nonaktif yang duplicate_of_id-nya menunjuk pemenang itu).

Sasaran: dokumen corpus_eksisting, is_active=false, duplicate_of_id terisi. Rencana tiap sasaran:
- BIARKAN: file_hash sama dengan pemenang (salinan identik) -> tetap nonaktif.
- PULIHKAN sebagai Abstrak/FAQ/Lampiran: doc_kind sasaran abstrak/faq/lampiran DAN pemenang ber-doc_kind utama (atau
  doc_kind pemenang tidak ditemukan) DAN kelompok tidak ambigu -> aktif kembali sebagai LAMPIRAN pemenang:
  is_active=true, is_attachment=true, attachment_label, parent_identity_key = kunci pemenang,
  parent_document_id = pemenang, identity_key=null, duplicate_of_id=null. Pemenang tidak diubah.
- MANUAL (hanya dilaporkan): doc_kind tidak ditemukan / utama / non_regulasi, pemenang bukan dokumen utama atau tidak
  aktif, atau kelompok memuat lebih dari satu dokumen ber-doc_kind utama (pola SEOJK 9/2015: bab-bab pedoman yang
  masing-masing "utama"). Kelompok ambigu tidak disentuh sama sekali.

doc_kind dicari di scan_candidates: document_id (hasil tarik), lalu match_document_id, lalu url kandidat = source_url
dokumen (dinormalisasi). Setiap pemulihan dicatat di audit ACTIVATE_DOCUMENT (sebelum/sesudah + alasan). Berkas PDF
tidak disentuh: penautan hanya mengisi parent_document_id, tidak memindahkan/menamai ulang berkas.

Pemakaian (DB dari DATABASE_URL / .env seperti aplikasi):
    python scripts/pulihkan_lampiran_duplikat.py                          # dry-run, transaksi READ ONLY
    python scripts/pulihkan_lampiran_duplikat.py --kelompok 355           # dry-run satu kelompok (alias --id-induk)
    python scripts/pulihkan_lampiran_duplikat.py --csv /tmp/rencana.csv   # daftar yang sama ke CSV
    python scripts/pulihkan_lampiran_duplikat.py --kelompok 355 --terapkan   # ubah data; HANYA dengan izin
"""
import argparse
import csv
import difflib
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from sqlalchemy import or_, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

# HANYA modul/fungsi yang sudah ada di main 791b76b (lihat docstring).
from app.crawlers.url_utils import normalize_url  # noqa: E402
from app.models.document import Document  # noqa: E402
from app.models.enums import PeranDokumen  # noqa: E402
from app.models.scan_candidate import ScanCandidate  # noqa: E402
from app.services.attachment_service import detect_attachment_heuristic  # noqa: E402
from app.services.audit_service import ACTIVATE_DOCUMENT, record_audit  # noqa: E402

ALASAN = "pemulihan lampiran yang terlanjur dinonaktifkan sebagai duplikat"
# Salinan LABEL_LAMPIRAN_DOC_KIND (app/services/ingest_service.py, PR ini) agar skrip jalan di main lama.
LABEL_DOC_KIND = {"abstrak": "Abstrak", "faq": "FAQ", "lampiran": "Lampiran"}
# Pengaman tambahan (dry-run staging 5 Des): abstrak/FAQ yang judulnya jauh berbeda dari pemenang kemungkinan
# besar milik regulasi lain yang nomornya salah terbaca, jadi tidak dipulihkan otomatis (MANUAL).
AMBANG_JUDUL = 0.85
PULIHKAN = "PULIHKAN"
MANUAL = "MANUAL"
BIARKAN = "BIARKAN"
KOLOM_CSV = ("kelompok", "kunci_identitas", "peran", "id", "judul", "halaman", "hash", "doc_kind", "asal_doc_kind",
             "rencana", "keterangan")


@dataclass
class Anggota:
    doc: Document
    doc_kind: Optional[str]
    asal_doc_kind: Optional[str]          # document_id | match_document_id | source_url | None
    tindakan: Optional[str] = None        # PULIHKAN | MANUAL | BIARKAN (hanya sasaran)
    alasan: Optional[str] = None


@dataclass
class Kelompok:
    pemenang: Anggota
    sasaran: List[Anggota] = field(default_factory=list)
    ambigu: Optional[str] = None


def cari_doc_kind(db: Session, doc: Document) -> Tuple[Optional[str], Optional[str]]:
    """doc_kind asal dokumen dari scan_candidates (kandidat terbaru menang). Hanya SELECT."""
    for kolom, asal in ((ScanCandidate.document_id, "document_id"), (ScanCandidate.match_document_id, "match_document_id")):
        cand = db.query(ScanCandidate).filter(kolom == doc.id).order_by(ScanCandidate.id.desc()).first()
        if cand is not None:
            return (cand.doc_kind or "utama"), asal
    if doc.source_url:
        urls = {doc.source_url}
        if not doc.source_url.startswith("file://"):
            try:
                urls.add(normalize_url(doc.source_url))
            except Exception:
                pass
        cand = (db.query(ScanCandidate).filter(or_(*[ScanCandidate.url == u for u in urls]))
                .order_by(ScanCandidate.id.desc()).first())
        if cand is not None:
            return (cand.doc_kind or "utama"), "source_url"
    return None, None


def _norm_judul(teks: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (teks or "").lower())).strip()[:80]


def kemiripan_judul(a: Optional[str], b: Optional[str]) -> float:
    """1.0 bila judul sama (awalan sama >= 15 huruf); selain itu rasio difflib atas 80 huruf pertama."""
    x, y = _norm_judul(a), _norm_judul(b)
    if not x or not y:
        return 0.0
    n = min(len(x), len(y))
    if n >= 15 and x[:n] == y[:n]:
        return 1.0
    return difflib.SequenceMatcher(None, x, y).ratio()


def label_lampiran(a: Anggota) -> str:
    """Abstrak / FAQ / label lampiran dari judul/nama berkas ("Lampiran I"), selain itu "Lampiran"."""
    label = LABEL_DOC_KIND[a.doc_kind]
    if label == "Lampiran":
        is_att, att_label = detect_attachment_heuristic(title=a.doc.title, original_filename=a.doc.original_filename)
        label = att_label if is_att and att_label else label
    return label


def susun_rencana(db: Session, kelompok: Optional[int] = None) -> List[Kelompok]:
    """Rencana per kelompok, urut id pemenang. Hanya membaca."""
    q = db.query(Document).filter(
        Document.document_role == PeranDokumen.corpus_eksisting,
        Document.is_active == False,  # noqa: E712
        Document.duplicate_of_id.isnot(None),
    )
    if kelompok is not None:
        q = q.filter(Document.duplicate_of_id == kelompok)
    per_pemenang: Dict[int, List[Document]] = {}
    for d in q.order_by(Document.id).all():
        per_pemenang.setdefault(d.duplicate_of_id, []).append(d)

    hasil: List[Kelompok] = []
    for id_pemenang in sorted(per_pemenang):
        pemenang = db.get(Document, id_pemenang)
        if pemenang is None:
            continue
        k = Kelompok(pemenang=Anggota(pemenang, *cari_doc_kind(db, pemenang)))
        k.sasaran = [Anggota(d, *cari_doc_kind(db, d)) for d in per_pemenang[id_pemenang]]
        berbeda = [a for a in k.sasaran if not (a.doc.file_hash and a.doc.file_hash == pemenang.file_hash)]

        jumlah_utama = sum(1 for a in [k.pemenang, *berbeda] if a.doc_kind == "utama")
        if not pemenang.is_active or pemenang.is_attachment:
            k.ambigu = "pemenang tidak aktif atau berupa lampiran"
        elif k.pemenang.doc_kind not in (None, "utama"):
            k.ambigu = f"pemenang bukan dokumen utama (doc_kind={k.pemenang.doc_kind})"
        elif jumlah_utama > 1:
            k.ambigu = f"lebih dari satu dokumen utama dalam kelompok ({jumlah_utama})"

        for a in k.sasaran:
            if a not in berbeda:
                a.tindakan, a.alasan = BIARKAN, "salinan identik pemenang (hash sama)"
            elif k.ambigu:
                a.tindakan, a.alasan = MANUAL, f"kelompok ambigu: {k.ambigu}"
            elif a.doc_kind is None:
                a.tindakan, a.alasan = MANUAL, "doc_kind tidak ditemukan di scan_candidates"
            elif a.doc_kind in LABEL_DOC_KIND:
                mirip = kemiripan_judul(pemenang.title, a.doc.title)
                if mirip >= AMBANG_JUDUL:
                    a.tindakan, a.alasan = PULIHKAN, f"lampiran dari #{pemenang.id}"
                else:
                    a.tindakan, a.alasan = MANUAL, (f"judul berbeda dari pemenang (kemiripan {mirip:.2f}); "
                                                    "periksa metadata nomor/jenis")
            else:
                a.tindakan, a.alasan = MANUAL, f"doc_kind={a.doc_kind} (bukan abstrak/faq/lampiran)"
        hasil.append(k)
    return hasil


_KOLOM = ("is_active", "is_attachment", "attachment_label", "parent_identity_key", "parent_document_id",
          "identity_key", "duplicate_of_id", "deactivated_reason")


def terapkan(db: Session, rencana: Sequence[Kelompok]) -> int:
    """Pulihkan sasaran ber-tindakan PULIHKAN; satu transaksi, audit per dokumen. Mengembalikan jumlahnya."""
    n = 0
    for k in rencana:
        pemenang = k.pemenang.doc
        for a in k.sasaran:
            if a.tindakan != PULIHKAN:
                continue
            d = a.doc
            sebelum = {c: getattr(d, c) for c in _KOLOM}
            d.is_active = True
            d.deactivated_at = None
            d.deactivated_reason = None
            d.deactivated_by = None
            d.is_attachment = True
            d.attachment_label = label_lampiran(a)
            d.parent_identity_key = pemenang.identity_key or sebelum["identity_key"]
            d.parent_document_id = pemenang.id
            d.identity_key = None
            d.duplicate_of_id = None
            record_audit(
                db,
                action=ACTIVATE_DOCUMENT,
                target_resource=f"document:{d.id}",
                detail={
                    "alasan": ALASAN,
                    "kelompok": pemenang.id,
                    "doc_kind": a.doc_kind,
                    "asal_doc_kind": a.asal_doc_kind,
                    "before": sebelum,
                    "after": {c: getattr(d, c) for c in _KOLOM},
                },
                commit=False,
            )
            n += 1
    db.commit()
    return n


def _rencana_teks(a: Anggota, diterapkan: bool) -> str:
    if a.tindakan == PULIHKAN:
        return f"{'DIPULIHKAN' if diterapkan else 'PULIHKAN'} sebagai {label_lampiran(a)}"
    return a.tindakan


def baris_laporan(rencana: Sequence[Kelompok], diterapkan: bool = False) -> List[Dict[str, object]]:
    """Daftar yang sama untuk layar dan CSV: satu baris pemenang + satu baris per sasaran."""
    baris = []
    for k in rencana:
        p = k.pemenang
        for peran, a in [("pemenang", p)] + [("sasaran", s) for s in k.sasaran]:
            d = a.doc
            baris.append({
                "kelompok": p.doc.id,
                "kunci_identitas": p.doc.identity_key or "",
                "peran": peran,
                "id": d.id,
                "judul": (d.title or "")[:80],
                "halaman": d.page_count if d.page_count is not None else "",
                "hash": (d.file_hash or "")[:8],
                "doc_kind": a.doc_kind or "?",
                "asal_doc_kind": a.asal_doc_kind or "tidak ditemukan",
                "rencana": "" if peran == "pemenang" else _rencana_teks(a, diterapkan),
                "keterangan": (k.ambigu and f"AMBIGU: {k.ambigu}" or "") if peran == "pemenang" else (a.alasan or ""),
            })
    return baris


def ringkasan(rencana: Sequence[Kelompok], diterapkan: bool) -> Dict[str, int]:
    semua = [a for k in rencana for a in k.sasaran]
    return {
        "kelompok": len(rencana),
        "sasaran": len(semua),
        "dipulihkan" if diterapkan else "akan_dipulihkan": sum(a.tindakan == PULIHKAN for a in semua),
        "perlu_keputusan_manual": sum(a.tindakan == MANUAL for a in semua),
        "doc_kind_tidak_ditemukan": sum(a.doc_kind is None and a.tindakan != BIARKAN for a in semua),
        "salinan_identik_dibiarkan": sum(a.tindakan == BIARKAN for a in semua),
    }


def cetak(rencana: Sequence[Kelompok], diterapkan: bool) -> Dict[str, int]:
    kelompok_sebelumnya = None
    for b in baris_laporan(rencana, diterapkan):
        if b["kelompok"] != kelompok_sebelumnya:
            kelompok_sebelumnya = b["kelompok"]
            print(f"\n=== Kelompok #{b['kelompok']} — kunci {b['kunci_identitas']!r}"
                  + (f" — {b['keterangan']}" if b["keterangan"] else ""))
        rencana_kol = "pemenang" if b["peran"] == "pemenang" else b["rencana"]
        ket = "" if b["peran"] == "pemenang" or not b["keterangan"] else f"  ({b['keterangan']})"
        print(f"  {rencana_kol:<28} id={b['id']:<7} hal={b['halaman']!s:<4} hash={b['hash']} "
              f"doc_kind={b['doc_kind']} [{b['asal_doc_kind']}] judul={b['judul']!r}{ket}")
    r = ringkasan(rencana, diterapkan)
    print("\nRingkasan: " + ", ".join(f"{k}={v}" for k, v in r.items()))
    per_kind = Counter(a.doc_kind or "?" for k in rencana for a in k.sasaran)
    print("Sasaran per doc_kind: " + (", ".join(f"{k}={v}" for k, v in sorted(per_kind.items())) or "-"))
    return r


def tulis_csv(path: str, rencana: Sequence[Kelompok], diterapkan: bool) -> int:
    baris = baris_laporan(rencana, diterapkan)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM: terbaca rapi di Excel
        w = csv.DictWriter(f, fieldnames=KOLOM_CSV)
        w.writeheader()
        w.writerows(baris)
    return len(baris)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pulihkan abstrak/FAQ/lampiran yang dinonaktifkan sebagai duplikat")
    parser.add_argument("--terapkan", action="store_true", help="Ubah data (bawaan: dry-run READ ONLY)")
    parser.add_argument("--kelompok", "--id-induk", dest="kelompok", type=int, default=None,
                        help="Batasi ke satu kelompok: id dokumen pemenang (duplicate_of_id)")
    parser.add_argument("--csv", dest="csv_path", default=None, help="Tulis daftar rencana yang sama ke berkas CSV")
    args = parser.parse_args(argv)

    from app import database

    print(f"Database: {database.engine.url.database} — "
          + ("MENERAPKAN perubahan" if args.terapkan else "dry-run (baca-saja)"))
    with database.SessionLocal() as db:
        if not args.terapkan:
            db.execute(text("SET TRANSACTION READ ONLY"))
        rencana = susun_rencana(db, args.kelompok)
        if args.terapkan:
            terapkan(db, rencana)
        cetak(rencana, diterapkan=args.terapkan)
        if args.csv_path:
            n = tulis_csv(args.csv_path, rencana, diterapkan=args.terapkan)
            print(f"CSV: {n} baris ditulis ke {args.csv_path}")
        if not args.terapkan:
            db.rollback()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
