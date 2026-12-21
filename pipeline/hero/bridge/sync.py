"""Cermin korpus backend → katalog HERO, agar mesin analisa bekerja di atas
data yang sama dengan yang dilihat frontend.

**Kenapa dicermin, bukan dibaca langsung?** Harmonisasi (URD 3.4) tidak
membandingkan dua dokumen; ia membandingkan **setiap pasal draft terhadap
setiap pasal korpus**, lalu menanyakan status hukum tiap pembanding ke graf
relasi dan mencari calon pembanding di register yang belum terunduh. Mesin itu
sudah ada, teruji (``tests/test_harmonisasi.py``), dan terkalibrasi terhadap
14 pasangan peraturan perubahan — semuanya di atas katalog SQLite. Mencerminkan
korpus satu kali jauh lebih murah dan lebih aman daripada menulis ulang mesin
harmonisasi, vektor, graf, dan mutu data untuk dua jenis basis data.

Isi cermin adalah **data turunan**: boleh dihapus kapan saja dan dibangun ulang
dengan ``hero bridge sinkron``. Sumber kebenaran tetap Postgres backend.

Satu PDF yang masuk dua kali — lewat backend *dan* lewat ``hero scrape`` —
punya SHA-256 yang sama, jadi di katalog ia tetap satu baris; ``doc_map`` di
buku besar jembatan menjaga kedua identitasnya tetap tersambung.
"""
from __future__ import annotations

import re
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Sequence

from hero.bridge import mapping, pg
from hero.bridge.state import BridgeState, default_path
from hero.config import Settings
from hero.kb.catalog import Catalog
from hero.models import IngestRecord, RegulationMetadata

log = logging.getLogger("hero.bridge.sync")

# processing_status backend yang layak masuk korpus. 'diterima'/'diproses'
# belum punya teks; 'gagal'/'ditolak' tidak punya isi yang bisa dibandingkan.
SYNCABLE = ("terindeks", "perlu_koreksi")

# status_keberlakuan backend → reg_status katalog HERO. Draft (document_role
# = draft_kajian) selalu menjadi 'rancangan' apa pun status keberlakuannya,
# karena ADR-03 mengeluarkan rancangan dari korpus pembanding.
REG_STATUS = {"berlaku": "berlaku", "diubah": "diubah", "dicabut": "dicabut", "belum_berlaku": "belum_berlaku",
              "tidak_diketahui": "unknown"}


def versi_backend(extracted_at: Any, updated_at: Any) -> str:
    """Penanda kesegaran satu dokumen: berubah bila diekstraksi ulang atau metadata/statusnya berubah."""
    return f"{extracted_at or '-'}|{updated_at or '-'}"


def versi_dokumen(document_id: int, dsn: str | None = None) -> str | None:
    """``versi_backend`` baris Postgres saat ini; None bila dokumennya tak ada."""
    conn = pg.connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT extracted_at, updated_at FROM documents WHERE id = %s", (int(document_id),))
            r = cur.fetchone()
            return versi_backend(r[0], r[1]) if r else None
    finally:
        conn.close()


@dataclass
class SyncReport:
    dokumen: int = 0
    pasal: int = 0
    dilewati_tanpa_teks: int = 0
    dilewati_tanpa_pasal: int = 0
    draft: int = 0
    halaman_terisi: int = 0
    halaman_kosong: int = 0
    halaman_dari_backend: bool = False
    detik: float = 0.0
    galat: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"dokumen": self.dokumen, "pasal": self.pasal, "draft": self.draft,
                "dilewati_tanpa_teks": self.dilewati_tanpa_teks,
                "dilewati_tanpa_pasal": self.dilewati_tanpa_pasal,
                "halaman_pasal_terisi": self.halaman_terisi,
                "halaman_pasal_kosong": self.halaman_kosong,
                "halaman_dari_backend": self.halaman_dari_backend,
                "detik": round(self.detik, 1), "galat": self.galat[:10]}


DOC_SQL = """
SELECT d.id, d.title, d.regulation_number, d.regulation_type, d.regulation_year,
       d.release_date, d.effective_date, d.bidang, d.status_keberlakuan, d.document_role,
       d.access_classification, d.processing_status, d.file_hash, d.file_size_bytes,
       d.original_filename, d.standardized_filename, d.file_path_pdf, d.source_url,
       d.extraction_method, d.extraction_engine, d.full_text, d.created_at, d.extracted_at, d.updated_at,
       d.is_active
FROM documents d
WHERE d.processing_status = ANY(%s)
{extra}
ORDER BY d.is_active, d.id
{limit}
"""

ART_SQL = """
SELECT a.document_id, a.article_number, a.chapter_title, a.content_text, a.order_index,
       a.level{kolom_halaman}
FROM articles a
WHERE a.document_id = ANY(%s) AND a.level = 'pasal'
ORDER BY a.document_id, COALESCE(a.order_index, a.id), a.id
"""


def _punya_kolom_halaman(conn) -> bool:
    """Apakah ``articles.page`` ada di skema backend ini.

    Ditanyakan, bukan diasumsikan: kolomnya baru ada sejak migrasi kontrak
    pasal Langkah 13, dan menyebut kolom yang belum ada akan menggagalkan
    seluruh cermin korpus — bukan hanya halamannya."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'articles' AND column_name = 'page'")
        return cur.fetchone() is not None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    return str(value)[:10] or None


_BAB = re.compile(r"^\s*BAB\s+([IVXLCDM]+|\d+[A-Z]?)\b\s*(?:[—–\-:.]\s*)?(.*)$", re.IGNORECASE)


def _daftar_bab(labels: list[str | None]) -> list[dict[str, str]]:
    """Label bab per pasal ("BAB II — Ketentuan Umum") → daftar bab berurutan tanpa duplikat.

    Label yang tidak berpola BAB (mis. "Penjelasan") dilewati, bukan ditebak."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for lab in labels:
        m = _BAB.match(lab or "")
        if not m:
            continue
        nomor = m.group(1).upper()
        if nomor in seen:
            continue
        seen.add(nomor)
        out.append({"number": nomor, "title": m.group(2).strip()})
    return out


def _halaman(value) -> int | None:
    """Halaman 1-indexed dari backend, atau None bila tidak masuk akal."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n >= 1 else None


def _record(row: dict[str, Any], doc_id: str,
            local_md: dict[str, Any] | None = None) -> IngestRecord:
    """Baris backend → IngestRecord katalog.

    Nilai yang **dimiliki backend** (judul, nomor, jenis, tanggal, status)
    selalu menang — pengguna bisa mengoreksinya manual di UI dan koreksi itu
    tidak boleh ditimpa. Nilai yang **tidak punya tempat di skema backend**
    (dasar hukum, penerbit) diambil dari catatan ekstraksi lokal.
    """
    local_md = local_md or {}
    is_draft = (row.get("document_role") or "") == "draft_kajian"
    reg_status = "rancangan" if is_draft else REG_STATUS.get(
        row.get("status_keberlakuan") or "", "unknown")
    if reg_status == "unknown" and local_md.get("status") in ("berlaku", "belum_berlaku", "diubah", "dicabut"):
        reg_status = local_md["status"]        # terbaca dari teks dokumen
    md = RegulationMetadata(
        title=row.get("title"),
        subject=row.get("title"),          # judul backend adalah perihal ("tentang …")
        doc_type=row.get("regulation_type") or local_md.get("doc_type"),
        number=row.get("regulation_number") or local_md.get("number"),
        year=row.get("regulation_year") or local_md.get("year"),
        issuing_body=local_md.get("issuing_body"),
        legal_basis=list(local_md.get("legal_basis") or []),
        status=reg_status,
        confidence=float(local_md.get("confidence") or 0.0),
    )
    md.issued_date = _parse_date(row.get("release_date")) or _parse_date(local_md.get("issued_date"))
    md.effective_date = _parse_date(row.get("effective_date")) or _parse_date(local_md.get("effective_date"))
    return IngestRecord(
        doc_id=doc_id,
        sha256=row["file_hash"],
        source_type="backend",
        source_name="hero-backend",
        source_ref=row.get("source_url") or f"backend:document/{row['id']}",
        original_filename=row.get("original_filename") or row.get("standardized_filename")
        or f"dokumen-{row['id']}.pdf",
        stored_path=row.get("file_path_pdf"),
        page_count=int(local_md.get("page_count") or 0),
        category=row.get("bidang"),
        size_bytes=int(row.get("file_size_bytes") or 0),
        is_scanned=(row.get("extraction_method") or "") == "ocr",
        # Dokumen yang dinonaktifkan di backend (mis. duplikat identitas) tetap dicermin agar bisa
        # dibuka, tetapi tidak ikut korpus dan tidak membuat node graf (lihat ``load_register``).
        status="nonaktif" if row.get("is_active") is False else "ingested",
        reason=f"cermin backend (processing_status={row.get('processing_status')})",
        metadata=md,
    )


def _parse_date(value: Any):
    from datetime import date

    if value is None or isinstance(value, date):
        return value if isinstance(value, date) else None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def mirror(settings: Settings, *, dsn: str | None = None, limit: int | None = None,
           document_ids: Sequence[int] | None = None, include_drafts: bool = True,
           state: BridgeState | None = None,
           progress: Callable[[str], None] | None = None) -> SyncReport:
    """Tarik dokumen + pasal backend ke katalog HERO. Idempoten."""
    say = progress or (lambda m: None)
    rep = SyncReport()
    started = time.perf_counter()
    own_state = state is None
    st = state or BridgeState(default_path(settings))
    conn = pg.connect(dsn)
    try:
        extra = []
        params: list[Any] = [list(SYNCABLE)]
        if document_ids:
            extra.append("AND d.id = ANY(%s)")
            params.append([int(i) for i in document_ids])
        if not include_drafts:
            extra.append("AND d.document_role <> 'draft_kajian'")
        sql = DOC_SQL.format(extra="\n".join(extra),
                             limit=f"LIMIT {int(limit)}" if limit else "")
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [c.name for c in cur.description]
            docs = [dict(zip(cols, r)) for r in cur.fetchall()]
        say(f"{len(docs)} dokumen berstatus {'/'.join(SYNCABLE)} di backend")
        if not docs:
            rep.detik = time.perf_counter() - started
            return rep

        ids = [d["id"] for d in docs]
        halaman_dari_backend = _punya_kolom_halaman(conn)
        rep.halaman_dari_backend = halaman_dari_backend
        sql = ART_SQL.format(kolom_halaman=", a.page" if halaman_dari_backend else "")
        with conn.cursor() as cur:
            cur.execute(sql, (ids,))
            acols = [c.name for c in cur.description]
            arts_by_doc: dict[int, list[dict[str, Any]]] = {}
            for r in cur.fetchall():
                a = dict(zip(acols, r))
                arts_by_doc.setdefault(int(a["document_id"]), []).append(a)
        say(f"{sum(len(v) for v in arts_by_doc.values())} pasal terbaca")

        pages = st.all_pages()
        metas = st.all_metadata()
        with Catalog(settings.catalog_db) as cat:
            for d in docs:
                bid = int(d["id"])
                if not d.get("file_hash"):
                    rep.galat.append(f"dokumen {bid} tanpa file_hash — dilewati")
                    continue
                text = d.get("full_text") or ""
                arts = arts_by_doc.get(bid, [])
                if not text and not arts:
                    rep.dilewati_tanpa_teks += 1
                    continue
                doc_id = f"be-{bid}"
                rec = _record(d, doc_id, metas.get(bid))
                cat.upsert_document(rec)
                # Satu sha256 = satu baris: bila PDF ini sudah ada di katalog
                # dari jalur scraping, doc_id aslinya yang dipakai.
                existing = cat.exists(rec.sha256)
                if existing is not None:
                    doc_id = existing["doc_id"]
                    # ``upsert_document`` mempertahankan tahun lama bila yang baru kosong, sehingga
                    # tahun yang dulu salah terbaca tidak hilang walau draf sudah diekstraksi ulang
                    # (UAT 2.4). Hanya draf: tahun korpus ikut membentuk kunci graf.
                    if rec.metadata.status == "rancangan" and existing["year"] != rec.metadata.year:
                        cat.set_year(doc_id, rec.metadata.year)
                st.map_document(bid, doc_id, rec.sha256, versi_backend(d.get("extracted_at"), d.get("updated_at")))

                page_map = pages.get(bid, {})
                rows = []
                for a in arts:
                    label = str(a.get("article_number") or "").strip()
                    # Katalog HERO menyimpan nomor polos ("4"), backend menyimpan
                    # labelnya ("Pasal 4"). Buku besar halaman memakai label.
                    num = mapping.pasal_number(label)
                    # Halaman dari backend lebih dipercaya daripada buku besar
                    # lokal: ia berlaku untuk semua dokumen, termasuk yang
                    # diekstraksi worker lain atau di mesin lain. Buku besar
                    # tetap dipakai untuk dokumen yang diekstraksi sebelum
                    # kolom halaman ada di backend.
                    pg_no = _halaman(a.get("page")) or page_map.get(label) or page_map.get(num)
                    if pg_no is None:
                        rep.halaman_kosong += 1
                    else:
                        rep.halaman_terisi += 1
                    rows.append({"number": num, "bab": a.get("chapter_title"),
                                 "page": pg_no, "text": a.get("content_text") or ""})
                if rows:
                    cat.save_articles(doc_id, rows)
                else:
                    rep.dilewati_tanpa_pasal += 1
                cat.save_text(doc_id, text, structure={
                    "has_structure": bool(rows), "article_count": len(rows),
                    "bab_count": len({r["bab"] for r in rows if r["bab"]}),
                    # Daftar BAB dibutuhkan penyusun kerangka (analysis.framework). Tanpa
                    # ini kerangka kosong untuk SEMUA dokumen yang lewat jalur produksi
                    # (backend → cermin → analisa), walau pasalnya lengkap — terlihat pada
                    # uji ujung-ke-ujung 19 Okt 2026.
                    "babs": _daftar_bab([r["bab"] for r in rows]),
                    "sections": [], "sumber": "cermin-backend"})
                rep.dokumen += 1
                rep.pasal += len(rows)
                if (d.get("document_role") or "") == "draft_kajian":
                    rep.draft += 1
                if rep.dokumen % 50 == 0:
                    say(f"  {rep.dokumen}/{len(docs)} dokumen")
        st.log("sinkron", "backend", rep.as_dict())
    finally:
        conn.close()
        if own_state:
            st.close()
    rep.detik = time.perf_counter() - started
    return rep


def id_dokumen_untuk_ulang(dsn: str | None = None, *, sebelum: datetime, tanpa_tanggal: bool = False,
                           jenis: Sequence[str] = (), maks: int = 100) -> list[int]:
    """Dokumen backend yang layak diekstraksi ulang, paling lama dulu, paling banyak ``maks``.

    ``sebelum`` wajib: hanya dokumen yang terakhir diekstraksi SEBELUM kode baru dipasang. Tanpa
    batas itu dokumen yang memang tak punya tanggal tertulis akan terpilih lagi di setiap putaran."""
    where = ["processing_status = ANY(%s)", "is_active", "(extracted_at IS NULL OR extracted_at < %s)"]
    params: list[Any] = [list(SYNCABLE), sebelum]
    if tanpa_tanggal:
        where.append("effective_date IS NULL")
    if jenis:
        where.append("regulation_type = ANY(%s)")
        params.append([j.upper() for j in jenis])
    params.append(int(maks))
    conn = pg.connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT id FROM documents WHERE {' AND '.join(where)} ORDER BY id LIMIT %s", params)
            return [int(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()


def backend_documents(dsn: str | None = None, *, role: str | None = None,
                      limit: int = 50) -> list[dict[str, Any]]:
    """Daftar ringkas dokumen backend — untuk memilih draft di CLI/layar."""
    conn = pg.connect(dsn)
    try:
        where = ["processing_status = ANY(%s)"]
        params: list[Any] = [list(SYNCABLE)]
        if role:
            where.append("document_role = %s")
            params.append(role)
        params.append(int(limit))
        with conn.cursor() as cur:
            cur.execute(f"SELECT id, title, regulation_number, regulation_type, regulation_year, "
                        f"document_role, status_keberlakuan, access_classification, "
                        f"processing_status FROM documents WHERE {' AND '.join(where)} "
                        f"ORDER BY id DESC LIMIT %s", params)
            cols = [c.name for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()
