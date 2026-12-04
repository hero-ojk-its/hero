"""
scripts/laporan_bidang.py
Laporan BACA-SAJA nilai `bidang` di tabel `documents` (issue #275).

Mencetak setiap nilai `bidang` yang berbeda beserta jumlah barisnya, hasil `normalisasi_bidang`-nya,
ringkasan per kode kategori sesudah dinormalkan, dan daftar nilai yang tidak dikenali. Skrip ini
TIDAK mengubah data: transaksi dibuka READ ONLY dan tidak ada UPDATE. Gunanya untuk verifikasi di
staging sebelum/sesudah data dinormalkan oleh lapisan data (pipeline).

Pemakaian (DB diambil dari DATABASE_URL / .env seperti aplikasi):
    python scripts/laporan_bidang.py
"""
import sys
from collections import Counter
from pathlib import Path
from typing import List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from sqlalchemy import func, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.document import Document  # noqa: E402
from app.services.bidang_baku import KODE_BIDANG, normalisasi_bidang  # noqa: E402

Baris = Tuple[Optional[str], int, Optional[str]]  # (nilai mentah, jumlah, hasil normalisasi)


def kumpulkan(db: Session) -> List[Baris]:
    """Nilai `bidang` berbeda + jumlah + hasil normalisasinya, terbanyak dulu. Hanya SELECT."""
    hasil = (
        db.query(Document.bidang, func.count(Document.id))
        .group_by(Document.bidang)
        .all()
    )
    baris = [(nilai, jumlah, normalisasi_bidang(nilai)) for nilai, jumlah in hasil]
    return sorted(baris, key=lambda b: (-b[1], b[0] or ""))


def tidak_dikenali(baris: List[Baris]) -> List[Baris]:
    return [b for b in baris if b[2] is not None and b[2] not in KODE_BIDANG]


def cetak(baris: List[Baris]) -> None:
    print(f"{'jumlah':>7}  {'nilai bidang sekarang':<60} -> kode baku")
    for nilai, jumlah, kode in baris:
        tanda = "" if nilai == kode else "  (berubah)"
        print(f"{jumlah:>7}  {repr(nilai):<60} -> {kode!r}{tanda}")

    per_kode = Counter()
    for _, jumlah, kode in baris:
        per_kode[kode] += jumlah
    print(f"\nNilai berbeda sekarang: {len(baris)}; sesudah dinormalkan: {len(per_kode)}")
    for kode, jumlah in sorted(per_kode.items(), key=lambda kv: (-kv[1], kv[0] or "")):
        print(f"{jumlah:>7}  {kode!r}")

    asing = tidak_dikenali(baris)
    print(f"\nNilai tidak dikenali (disimpan apa adanya): {len(asing)}")
    for nilai, jumlah, _ in asing:
        print(f"{jumlah:>7}  {nilai!r}")


def main() -> int:
    from app.database import SessionLocal, engine

    print(f"Database: {engine.url.database} (baca-saja)\n")
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        cetak(kumpulkan(db))
        db.rollback()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
