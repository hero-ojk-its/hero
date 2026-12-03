"""Layanan analisa untuk layar Fase 2–3, berbicara dalam ID dokumen backend.

Backend tim memegang Fase 1 (ingest, knowledge base, pemindaian). Layar
**Analisa Regulasi** dan **Harmonisasi** butuh mesin yang tinggal di lapisan
data: ringkasan terstruktur per pasal, klasifikasi temuan harmonisasi,
pencarian makna. Layanan ini mengekspos mesin itu dengan satu aturan keras:

> Setiap ``document_id`` yang masuk dan keluar adalah **id dokumen backend**,
> bukan ``doc_id`` internal katalog. Frontend tidak perlu tahu lapisan data
> punya penomoran sendiri.

Dipasang di depan sebagai ``/api/v1/ml/*`` — satu baris di reverse proxy
(contoh Caddy ada di ``docs/INTEGRASI_BACKEND.md``), sehingga dari sisi
frontend ia satu asal dengan backend dan tidak ada CORS tambahan.

Kontrak lengkap: ``docs/API_CONTRACT_ML.md``. Skema mesin: ``/api/v1/ml/openapi.json``.

Semua keluaran membawa sumbernya (pasal + halaman + tautan PDF asli) dan
berlabel *Draft / Rekomendasi* — sistem tidak mengambil keputusan.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Optional

from hero.bridge.config import BridgeSettings, load_bridge_settings
from hero.bridge.state import BridgeState, default_path
from hero.config import Settings, load_settings

log = logging.getLogger("hero.bridge.ml_api")

NOTE = ("Draft / Rekomendasi — keluaran sistem bukan keputusan. Keputusan final tetap "
        "kewenangan Pengawas / unit terkait DPEA.")


class MlState:
    """Sumber daya yang mahal dibuat: katalog, buku besar, embedder, konfigurasi."""

    def __init__(self, settings: Settings, bridge: BridgeSettings,
                 harmonisasi_config: Path | None = None):
        self.settings = settings
        self.bridge = bridge
        self.harmonisasi_config = harmonisasi_config or Path("config/harmonisasi.yaml")
        self.state = BridgeState(default_path(settings))
        self._vs = None
        self._narrator = None
        self._embedder = None
        self._hcfg: dict[str, Any] | None = None
        self._pov: dict[str, Any] | None = None
        self._sync_guard = threading.Lock()
        self._sync_locks: dict[int, threading.Lock] = {}

    def catalog(self) -> sqlite3.Connection:
        """Koneksi baru per permintaan: SQLite + thread server tidak berteman."""
        conn = sqlite3.connect(str(self.settings.catalog_db), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    @property
    def vectors(self):
        if self._vs is None:
            from hero.vector import VectorService
            self._vs = VectorService(self.settings)
        return self._vs

    def prewarm(self) -> bool:
        """Muat pustaka LSA dan jalankan satu pencarian, di luar jalur permintaan.

        Tanpa ini kueri pertama setelah restart membayar pemuatan model dan
        pembukaan indeks (terukur 2,9 s di VPS — nyaris di batas NFR-02 3 detik).
        Hanya LSA/leksikal: model semantik besar tidak boleh dimuat diam-diam
        di server kecil, jadi tidak pernah dipanaskan di sini.
        """
        try:
            vs = self.vectors
            if vs.ready("lsa"):
                vs.search("pemanasan", "lsa", k=1)
                return True
        except Exception:                               # noqa: BLE001 — pemanasan tak boleh menjatuhkan layanan
            log.exception("pemanasan gagal; kueri pertama akan lebih lambat")
        return False

    @property
    def narrator(self):
        if self._narrator is None:
            from hero.analysis import AiNarrator
            self._narrator = AiNarrator(self.settings.analysis)
        return self._narrator

    @property
    def embedder(self):
        if self._embedder is None:
            from hero.bridge.embed import ArticleEmbedder
            self._embedder = ArticleEmbedder(self.settings, self.bridge)
        return self._embedder

    def pov(self) -> dict[str, Any]:
        """Profil PoV unit (config/pov.yaml; bila belum disalin ke workspace, bawaan repo)."""
        if self._pov is None:
            from hero.tanggapan.pov import load_profiles
            self._pov = load_profiles(self.harmonisasi_config.parent / "pov.yaml")
        return self._pov

    def hcfg(self) -> dict[str, Any]:
        if self._hcfg is None:
            from hero.harmonisasi.engine import load_config
            self._hcfg = load_config(self.harmonisasi_config)
        return self._hcfg

    @staticmethod
    def _mirror(*args: Any, **kwargs: Any):
        """Titik sambung untuk tes; impor ditunda karena sync.py menarik psycopg."""
        from hero.bridge.sync import mirror

        return mirror(*args, **kwargs)

    @staticmethod
    def _versi_backend(document_id: int) -> str | None:
        from hero.bridge.sync import versi_dokumen

        return versi_dokumen(document_id)

    def _basi(self, document_id: int) -> bool:
        """Apakah baris backend berubah (ekstraksi ulang, koreksi, status) sejak terakhir disalin?

        Satu kueri ringan per permintaan. Postgres tak terjangkau = anggap segar: lebih baik
        menjawab dari salinan lama daripada menggagalkan analisa."""
        try:
            terkini = self._versi_backend(document_id)
        except Exception as exc:                                  # noqa: BLE001
            log.warning("cek kesegaran dokumen %s dilewati: %s", document_id, exc)
            return False
        return terkini is not None and terkini != self.state.versi_for(document_id)

    # -- sinkron otomatis -------------------------------------------------
    def ensure_mapped(self, document_id: int) -> tuple[str | None, str | None]:
        """``(doc_id, alasan)``: dokumen yang belum tercermin ATAU sudah berubah di backend
        disalin SEKARANG, sebelum dianalisa.

        Dulu cermin hanya jalan lewat timer ``hero bridge sinkron``, sehingga
        dokumen yang baru diekstraksi menjawab 404 sampai putaran berikutnya
        (insiden dokumen 2006, 9 Nov 2026). Kini permintaan analisa/klausul/
        harmonisasi menyalin satu dokumen itu sendiri — sama persis dengan
        ``hero bridge sinkron --dokumen N --tanpa-graf`` (idempoten). Graf
        relasi dan indeks vektor sengaja tidak dibangun di jalur permintaan;
        keduanya tetap tugas timer.

        ``alasan`` terisi hanya bila tetap tidak bisa dipetakan, supaya 404
        menjelaskan sebabnya (belum diekstraksi, Postgres tak terjangkau, …).
        Matikan dengan ``HERO_ML_SINKRON_OTOMATIS=0``.
        """
        doc_id = self.state.doc_id_for(document_id)
        if os.environ.get("HERO_ML_SINKRON_OTOMATIS", "1").strip().lower() in ("0", "false", "off", "tidak"):
            return doc_id, None
        if doc_id is not None and not self._basi(document_id):
            return doc_id, None
        with self._sync_guard:                       # satu kunci per dokumen, bukan satu untuk semua
            kunci = self._sync_locks.setdefault(int(document_id), threading.Lock())
        with kunci:
            doc_id = self.state.doc_id_for(document_id)      # utas lain mungkin sudah menyalinnya
            if doc_id is not None and not self._basi(document_id):
                return doc_id, None
            lama = doc_id
            try:
                rep = self._mirror(self.settings, document_ids=[int(document_id)],
                                   include_drafts=True)
            except Exception as exc:                          # Postgres mati, DSN kosong, dsb.
                log.warning("sinkron otomatis dokumen %s gagal: %s", document_id, exc)
                if lama is not None:                                # salinan lama masih lebih baik dari 404
                    return lama, None
                return None, f"sinkron otomatis gagal ({type(exc).__name__}: {str(exc)[:160]})"
            doc_id = self.state.doc_id_for(document_id)
            if doc_id is not None:
                # Sedang diekstraksi ulang (backend 'diproses') tak disalin oleh mirror; pemetaan lama
                # tetap dipakai sampai ekstraksinya selesai.
                log.info("dokumen %s disalin otomatis ke lapisan data (%s pasal)", document_id, rep.pasal)
                return doc_id, None
            if rep.dilewati_tanpa_teks:
                return None, "dokumen belum diekstraksi (belum punya teks maupun pasal)"
            if rep.galat:
                return None, "; ".join(str(g) for g in rep.galat[:2])
            return None, ("dokumen tidak ada di backend atau statusnya belum 'terindeks'/'perlu_koreksi'")

    # -- penerjemah identitas -------------------------------------------
    def doc_id(self, document_id: int) -> str | None:
        return self.state.doc_id_for(document_id)

    def document_id(self, doc_id: str) -> int | None:
        return self.state.document_id_for(doc_id)

    def pdf_url(self, doc_id: str, page: int | None = None) -> str | None:
        """Tautan ke PDF asli di backend — tombol "buka PDF asli" (US-49a)."""
        bid = self.document_id(doc_id)
        if bid is None:
            return None
        suffix = f"#page={int(page)}" if page else ""
        return f"/api/v1/documents/{bid}/pdf{suffix}"


def _rewrite_refs(obj: Any, st: MlState) -> Any:
    """Ganti setiap ``doc_id`` katalog dengan ``document_id`` backend + tautan PDF.

    Dilakukan di satu tempat, rekursif, supaya tidak ada bentuk keluaran mesin
    (kandidat, temuan, alternatif, terdekat) yang lupa diterjemahkan ketika
    mesinnya berkembang.
    """
    if isinstance(obj, list):
        return [_rewrite_refs(x, st) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out = {k: _rewrite_refs(v, st) for k, v in obj.items()}
    doc_id = out.get("doc_id")
    if isinstance(doc_id, str):
        bid = st.document_id(doc_id)
        out["document_id"] = bid
        if "pdf" in out or "halaman" in out:
            out["pdf"] = st.pdf_url(doc_id, out.get("halaman"))
    return out


def create_app(settings: Settings | None = None, bridge: BridgeSettings | None = None,
               *, cors_origins: str = "*") -> "Any":
    from fastapi import Body, FastAPI, HTTPException, Query
    from fastapi.middleware.cors import CORSMiddleware

    settings = settings or load_settings()
    bridge = bridge or load_bridge_settings()
    st = MlState(settings, bridge)
    import threading
    threading.Thread(target=st.prewarm, daemon=True, name="hero-ml-prewarm").start()

    app = FastAPI(title="HERO — Layanan Analisa & Harmonisasi (lapisan data)",
                  version="1.0.0", docs_url="/docs", openapi_url="/openapi.json",
                  description=__doc__)
    origins = [o.strip() for o in cors_origins.split(",") if o.strip()] or ["*"]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=origins != ["*"],
                       allow_methods=["*"], allow_headers=["*"])

    # -- kesiapan --------------------------------------------------------
    @app.get("/health", tags=["meta"])
    def health() -> dict[str, Any]:
        """Apa yang siap dan apa yang belum — dengan cara memperbaiki yang belum."""
        conn = st.catalog()
        try:
            docs = conn.execute("SELECT COUNT(*) FROM documents WHERE status='ingested'"
                                ).fetchone()[0]
            pasal = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            halaman = conn.execute("SELECT COUNT(*) FROM articles WHERE page IS NOT NULL"
                                   ).fetchone()[0]
        except sqlite3.Error as exc:
            raise HTTPException(503, f"katalog tidak terbaca: {exc}") from exc
        finally:
            conn.close()
        vs = st.vectors
        peta = len(st.state.doc_map())
        siap = docs > 0 and peta > 0
        from hero.harmonisasi import semantik as _sem
        from hero.harmonisasi.engine import _lengkapi_semantik

        hcfg = st.hcfg()
        conn = st.catalog()
        try:
            _lengkapi_semantik(conn, hcfg)
        finally:
            conn.close()
        return {
            "status": "siap" if siap else "belum-siap",
            "korpus": {"dokumen": docs, "pasal": pasal, "pasal_berhalaman": halaman,
                       "dokumen_terpeta_ke_backend": peta},
            "vektor": {m: vs.ready(m) for m in ("lexical", "lsa", "semantic", "hybrid")},
            "mode_ai": settings.analysis.ai_enabled,
            # Kemiripan makna harmonisasi (#67): tanpa model, harmonisasi tetap jalan leksikal.
            "harmonisasi_semantik": _sem.status_ringan(hcfg),
            "langkah_berikutnya": [] if siap else [
                "jalankan 'hero bridge sinkron' untuk mencerminkan korpus backend",
                "lalu 'hero vector build' bila pencarian makna dipakai"],
            "catatan": NOTE,
        }

    # -- daftar dokumen (pemilih draft di UI) ----------------------------
    @app.get("/dokumen", tags=["dokumen"])
    def dokumen(peran: Optional[str] = Query(None, pattern="^(corpus_eksisting|draft_kajian)$"),
                limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
        """Dokumen backend yang sudah tercermin di lapisan data (siap dianalisa)."""
        peta = st.state.doc_map()
        conn = st.catalog()
        try:
            rows = []
            for bid, doc_id in sorted(peta.items(), reverse=True):
                d = conn.execute("SELECT doc_id, title, subject, doc_type, number, year, "
                                 "reg_status FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
                if d is None:
                    continue
                is_draft = (d["reg_status"] or "") == "rancangan"
                if peran == "draft_kajian" and not is_draft:
                    continue
                if peran == "corpus_eksisting" and is_draft:
                    continue
                rows.append({"document_id": bid, "judul": d["subject"] or d["title"],
                             "jenis": d["doc_type"], "nomor": d["number"], "tahun": d["year"],
                             "status": d["reg_status"],
                             "peran": "draft_kajian" if is_draft else "corpus_eksisting"})
                if len(rows) >= limit:
                    break
            return {"total": len(rows), "items": rows}
        finally:
            conn.close()

    # -- analisa (URD 3.3) ----------------------------------------------
    @app.get("/analisa/{document_id}", tags=["analisa"])
    def analisa(document_id: int,
                mode: str = Query("deterministik", pattern="^(deterministik|ai)$")) -> dict[str, Any]:
        """Ringkasan terstruktur & poin kunci berbasis pasal, tiap poin mengutip pasalnya."""
        from hero.analysis import analysis_payload

        doc_id = _require_mapped(st, document_id)
        conn = st.catalog()
        try:
            out = analysis_payload(conn, doc_id, mode=mode, narrator=st.narrator)
        finally:
            conn.close()
        if out is None:
            raise HTTPException(404, f"dokumen {document_id} belum punya pasal terbaca di "
                                     f"lapisan data — jalankan ekstraksi lalu 'hero bridge sinkron'")
        out["document_id"] = document_id
        out["pdf"] = st.pdf_url(doc_id)
        out["catatan"] = NOTE
        return out

    @app.get("/analisa/{document_id}/klausul", tags=["analisa"])
    def klausul(document_id: int, kebutuhan: str = Query(..., min_length=3),
                k: int = Query(5, ge=1, le=20)) -> dict[str, Any]:
        """Pasal yang relevan dengan kebutuhan pengguna (bahan checklist tanggapan)."""
        from hero.analysis.clauses import find_clauses

        doc_id = _require_mapped(st, document_id)
        res = find_clauses(st.vectors, doc_id, kebutuhan, k=k)
        return {"document_id": document_id, "kebutuhan": kebutuhan,
                "hasil": _rewrite_refs(res, st), "catatan": NOTE}

    # -- harmonisasi (URD 3.4) ------------------------------------------
    @app.post("/harmonisasi/{document_id}", tags=["harmonisasi"])
    def harmonisasi(document_id: int,
                    pembanding: Optional[list[int]] = Body(
                        None, description="Batasi korpus ke dokumen backend ini (opsional).")
                    ) -> dict[str, Any]:
        """Draft vs korpus, per pasal: kandidat, rujukan & statusnya, temuan berlabel.

        Label: menggantikan · memperjelas · pasal_baru · duplikasi · konflik.
        Tiap temuan membawa alasan yang menyebut pasal penyebabnya, perbedaan
        konkret, dan tautan ke PDF asli pembandingnya pada halaman yang tepat.
        """
        from hero.harmonisasi.engine import draft_from_catalog, harmonise

        doc_id = _require_mapped(st, document_id)
        # Korpus dibatasi SEBELUM pencocokan, bukan dengan membuang temuan sesudahnya:
        # pasal draft yang padanan terbaiknya tak diizinkan tetap dapat padanan
        # berikutnya yang boleh, dan ringkasan tetap cocok dengan daftar temuan.
        hanya = _doc_ids_pembanding(st, pembanding)
        conn = st.catalog()
        try:
            try:
                draft = draft_from_catalog(conn, doc_id)
            except KeyError as exc:
                raise HTTPException(404, str(exc)) from exc
            report = harmonise(conn, draft, st.hcfg(), hanya_dokumen=hanya)
        finally:
            conn.close()
        out = _rewrite_refs(report.to_dict(), st)
        out["draft"]["document_id"] = document_id
        return out

    # -- draft tanggapan berbasis PoV (URD 3.5) ---------------------------
    @app.get("/tanggapan/profil", tags=["tanggapan"])
    def tanggapan_profil() -> dict[str, Any]:
        """Profil PoV unit fungsi yang tersedia (FR-POV-01/07)."""
        return {"profil": [p.ringkas() for p in st.pov().values()]}

    @app.post("/tanggapan/{document_id}", tags=["tanggapan"])
    def tanggapan(document_id: int,
                  profil: Optional[str] = Query(None, description="id profil PoV; kosong = profil pertama"),
                  dengan_harmonisasi: bool = Query(True, description="sertakan temuan harmonisasi"),
                  sudah: Optional[dict[str, str]] = Body(
                      None, description="Tanggapan yang sudah ditulis analis per pasal, mis. "
                                        "{\"Pasal 5\": \"…\"} — untuk pemeriksaan kelengkapan."),
                  pembanding: Optional[list[int]] = Query(
                      None, description="Batasi korpus harmonisasi ke dokumen backend ini "
                                        "(sama seperti POST /harmonisasi).")
                  ) -> dict[str, Any]:
        """Draft tanggapan dari sudut pandang unit: pasal berdampak beserta alasannya (FR-POV-05),
        checklist pasal wajib ditanggapi (FR-POV-03), dan narasi berformat catatan dinas (FR-POV-04).
        Deterministik; keluaran berstatus Draft dan disunting analis sebelum diekspor."""
        from hero.harmonisasi.engine import draft_from_catalog, harmonise
        from hero.tanggapan.pov import pilih_profil, susun_tanggapan

        try:
            prof = pilih_profil(st.pov(), profil)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        doc_id = _require_mapped(st, document_id)
        conn = st.catalog()
        try:
            try:
                draft = draft_from_catalog(conn, doc_id)
            except KeyError as exc:
                raise HTTPException(404, str(exc)) from exc
            h = (harmonise(conn, draft, st.hcfg(),
                           hanya_dokumen=_doc_ids_pembanding(st, pembanding)).to_dict()
                 if dengan_harmonisasi else None)
        finally:
            conn.close()
        out = susun_tanggapan(draft.judul, draft.articles, prof, h, sudah).to_dict()
        out["draft"]["document_id"] = document_id
        return _rewrite_refs(out, st)

    # -- pencarian -------------------------------------------------------
    @app.get("/cari", tags=["pencarian"])
    def cari(q: str = Query(..., min_length=2),
             metode: str = Query("hybrid", pattern="^(lexical|lsa|semantic|hybrid|pgvector)$"),
             k: int = Query(10, ge=1, le=50)) -> dict[str, Any]:
        """Pencarian dokumen. ``pgvector`` mencari langsung di korpus backend."""
        if metode == "pgvector":
            return _cari_pgvector(st, q, k)
        if not st.vectors.ready(metode):
            raise HTTPException(503, f"indeks '{metode}' belum dibangun — jalankan 'hero vector build'")
        hits = st.vectors.search(q, metode, k=k)
        items = [{"document_id": st.document_id(h.doc_id), "doc_id": h.doc_id,
                  "skor": round(h.score, 4), "pasal": h.best_ref, "level": h.best_level,
                  "halaman": h.best_page, "kutipan": h.best_text[:400],
                  "pdf": st.pdf_url(h.doc_id, h.best_page)} for h in hits]
        return {"kueri": q, "metode": metode, "total": len(items), "items": items}

    @app.get("/pasal-mirip", tags=["pencarian"])
    def pasal_mirip(teks: str = Query(..., min_length=20),
                    k: int = Query(10, ge=1, le=50),
                    kecuali_dokumen: Optional[int] = Query(None),
                    hanya_publik: bool = Query(False)) -> dict[str, Any]:
        """Pasal termirip di korpus backend (pgvector) — pembanding cepat per potongan teks."""
        from hero.bridge import pg

        try:
            qvec = st.embedder.query_vector(teks)
            conn = pg.connect()
        except Exception as exc:                                  # noqa: BLE001
            raise HTTPException(503, f"pencarian vektor backend tidak siap: {exc}") from exc
        try:
            hits = pg.search_articles(conn, qvec, k, exclude_document_id=kecuali_dokumen,
                                      only_access="publik" if hanya_publik else None)
        finally:
            conn.close()
        for h in hits:
            h["pdf"] = f"/api/v1/documents/{h['document_id']}/pdf"
        return {"total": len(hits), "items": hits, "embedder": st.embedder.name,
                "mode": st.embedder.mode, "catatan": NOTE}

    return app


def _require_mapped(st: MlState, document_id: int) -> str:
    from fastapi import HTTPException

    doc_id, alasan = st.ensure_mapped(document_id)
    if doc_id is None:
        sebab = f" Penyebab: {alasan}." if alasan else ""
        raise HTTPException(404, f"dokumen {document_id} belum tercermin di lapisan data.{sebab} "
                                 f"Jalankan: hero bridge sinkron --dokumen {document_id}")
    return doc_id


def _doc_ids_pembanding(st: MlState, pembanding: Optional[list[int]]) -> Optional[set[str]]:
    """``document_id`` backend → ``doc_id`` katalog, untuk membatasi korpus harmonisasi.

    ``None`` (tidak dibatasi) dibedakan dari himpunan kosong: himpunan kosong berarti
    tidak ada satu pun pembanding yang boleh dibandingkan, dan laporannya harus
    mengatakan itu, bukan diam-diam membandingkan seluruh Knowledge Base.
    """
    if not pembanding:
        return None
    peta = st.state.doc_map()
    return {doc_id for bid in pembanding if (doc_id := peta.get(int(bid))) is not None}


def _cari_pgvector(st: MlState, q: str, k: int) -> dict[str, Any]:
    from fastapi import HTTPException

    from hero.bridge import pg

    try:
        qvec = st.embedder.query_vector(q)
        conn = pg.connect()
    except Exception as exc:                                      # noqa: BLE001
        raise HTTPException(503, f"pgvector tidak siap: {exc}") from exc
    try:
        hits = pg.search_articles(conn, qvec, k)
    finally:
        conn.close()
    return {"kueri": q, "metode": "pgvector", "total": len(hits),
            "items": [{"document_id": h["document_id"], "skor": h["skor"], "pasal": h["pasal"],
                       "halaman": None, "kutipan": h["kutipan"], "judul": h["judul"],
                       "pdf": f"/api/v1/documents/{h['document_id']}/pdf"} for h in hits],
            "embedder": st.embedder.name}


def app_from_env():
    """Factory untuk uvicorn: konfigurasi dari ``HERO_CONFIG`` & ``HERO_ML_CORS``."""
    import os

    return create_app(cors_origins=os.environ.get("HERO_ML_CORS", "*"))
