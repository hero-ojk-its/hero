"""Klien HTTP untuk endpoint internal backend HERO (``/api/v1/internal/*``).

Satu kelas, satu sesi ``requests``, satu header kunci API. Hanya kegagalan
sementara yang diulang (timeout, reset koneksi, 429, 5xx) — kesalahan 4xx
adalah kontrak yang dilanggar dan harus terlihat, bukan diulang sampai habis.

Kontrak yang diikuti: ``backend/docs/api/ingest-extraction-contract.md`` dan
``backend/docs/api/crawler-adapter-contract.md``. Perubahan di kedua berkas itu
harus tercermin di sini dan di ``hero/bridge/mapping.py``.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Iterable

import requests

from hero.bridge.config import BridgeSettings

log = logging.getLogger("hero.bridge.client")

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
RETRY_EXC = (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError)

# Field kontrak pasal "Langkah 13" (backend PR #115). Backend yang lebih lama
# mengabaikannya tanpa galat, jadi kemampuannya harus dipastikan, bukan diasumsikan.
_CONTRACT_FIELDS = ("page", "parent_order_index", "replace_document_ids")
_CONTRACT_V2 = dict.fromkeys(_CONTRACT_FIELDS, True)
_CONTRACT_V1 = dict.fromkeys(_CONTRACT_FIELDS, False)


class BackendError(RuntimeError):
    """Permintaan ke backend gagal dengan cara yang tidak bisa diulang."""

    def __init__(self, status: int | None, detail: Any, *, method: str = "", url: str = ""):
        self.status = status
        self.detail = detail
        where = f"{method} {url}".strip()
        super().__init__(f"backend {status or 'tidak dapat dihubungi'} pada {where}: {detail}")


class BackendClient:
    """Pembungkus tipis endpoint internal. Semua metode mengembalikan JSON terurai."""

    def __init__(self, settings: BridgeSettings | None = None, *,
                 session: requests.Session | None = None):
        self.s = settings or BridgeSettings()
        self.http = session or requests.Session()
        self.http.headers.update({
            "X-Internal-API-Key": self.s.api_key,
            "Accept": "application/json",
            "User-Agent": "HERO-DataBridge/1.0 (pipeline/hero)",
        })
        self._contract: dict[str, bool] | None = None

    # -- dasar ----------------------------------------------------------
    def _request(self, method: str, path: str, *, retries: int = 3,
                 backoff: float = 1.0, stream: bool = False, **kw) -> requests.Response:
        url = self.s.url(path)
        kw.setdefault("timeout", self.s.request_timeout)
        kw.setdefault("verify", self.s.verify_tls)
        last: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                r = self.http.request(method, url, stream=stream, **kw)
            except RETRY_EXC as exc:
                last = exc
                if attempt == retries:
                    raise BackendError(None, exc, method=method, url=url) from exc
            else:
                if r.status_code in RETRY_STATUS and attempt < retries:
                    last = BackendError(r.status_code, _detail(r), method=method, url=url)
                elif r.status_code >= 400:
                    raise BackendError(r.status_code, _detail(r), method=method, url=url)
                else:
                    return r
            wait = backoff * (2 ** (attempt - 1))
            log.warning("percobaan %s/%s gagal (%s) — menunggu %.1fs", attempt, retries, last, wait)
            time.sleep(wait)
        raise BackendError(None, last, method=method, url=url)   # pragma: no cover

    def _json(self, method: str, path: str, **kw) -> Any:
        r = self._request(method, path, **kw)
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError as exc:
            raise BackendError(r.status_code, f"respons bukan JSON: {r.text[:200]}",
                               method=method, url=self.s.url(path)) from exc

    # -- kesehatan & diagnosa -------------------------------------------
    def health(self) -> dict[str, Any]:
        """``GET /health`` — tanpa kunci API, dipakai ``hero bridge status``."""
        return self._json("GET", "/health", retries=1)

    def ping_internal(self) -> bool:
        """Apakah kunci API internal diterima? **Tanpa mengubah apa pun di backend.**

        Versi awal memakai ``POST /internal/extraction/claim?limit=1`` dengan dokumen
        "klaim 0 dokumen tidak mengubah apa pun" — keliru: backend mewajibkan
        ``limit ≥ 1``, jadi setiap ``hero bridge status`` benar-benar mengklaim satu
        dokumen, menaikkan ``extraction_attempts`` (batas 3), dan membiarkannya
        ``diproses`` selama 30 menit. Ditemukan pada uji ujung-ke-ujung 19 Okt 2026.

        Sekarang yang dipakai adalah rute baca yang dilindungi kunci yang sama,
        untuk dokumen yang pasti tidak ada: kunci benar → 404, kunci salah → 401.
        """
        try:
            self._json("GET", "/api/v1/internal/documents/0/pdf", retries=1)
            return True                      # tak terjadi di praktik; tetap berarti diterima
        except BackendError as exc:
            if exc.status in (401, 403):
                return False
            if exc.status == 404:
                return True
            raise

    # -- alur pindai (mode push) ----------------------------------------
    def claim_scans(self, limit: int = 1) -> list[dict[str, Any]]:
        return self._json("POST", "/api/v1/internal/scans/claim",
                          params={"limit": max(1, min(5, limit))}) or []

    def push_candidates(self, scan_id: int, candidates: Iterable[dict[str, Any]], *,
                        pages_visited: int = 0, done: bool = False, truncated: bool = False,
                        errors: list[str] | None = None, error: str | None = None) -> dict[str, Any]:
        body = {"candidates": list(candidates), "pages_visited": int(pages_visited),
                "done": bool(done), "truncated": bool(truncated),
                "errors": errors or [], "error": error}
        return self._json("POST", f"/api/v1/internal/scans/{scan_id}/candidates", json=body)

    # -- alur ekstraksi --------------------------------------------------
    def claim_extraction(self, limit: int = 5) -> list[dict[str, Any]]:
        return self._json("POST", "/api/v1/internal/extraction/claim",
                          params={"limit": max(1, min(50, limit))}) or []

    def download_pdf(self, document_id: int, dest: Path, *, chunk: int = 1 << 20) -> Path:
        """Unduh PDF asli ke ``dest``. Berkas ditulis utuh atau tidak ditulis sama sekali."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        r = self._request("GET", f"/api/v1/internal/documents/{document_id}/pdf", stream=True)
        try:
            with open(tmp, "wb") as fh:
                for block in r.iter_content(chunk_size=chunk):
                    if block:
                        fh.write(block)
            tmp.replace(dest)
        finally:
            r.close()
            tmp.unlink(missing_ok=True)
        return dest

    def patch_extraction(self, document_id: int, payload: dict[str, Any], *,
                         force: bool = False) -> dict[str, Any]:
        return self._json("PATCH", f"/api/v1/internal/documents/{document_id}/extraction",
                          params={"force": str(bool(force)).lower()}, json=payload)

    def post_articles(self, articles: list[dict[str, Any]], *,
                      replace_document_ids: list[int] | None = None) -> dict[str, Any]:
        """Kirim satu batch pasal. ``replace_document_ids`` menghapus pasal lama
        dokumen itu lebih dulu, dalam transaksi yang sama (kontrak Langkah 13).

        Jangan panggil dengan ``replace_document_ids`` sebelum
        :meth:`article_contract` memastikan backend mendukungnya: backend lama
        **mengabaikan field yang tidak dikenalnya tanpa bersuara**, sehingga
        permintaan yang kita kira "ganti" justru menambah pasal ganda.
        """
        if not articles:
            return {"status": "ok", "inserted_count": 0, "message": "tidak ada pasal"}
        body: dict[str, Any] = {"articles": articles}
        if replace_document_ids:
            body["replace_document_ids"] = [int(i) for i in replace_document_ids]
        res = self._json("POST", "/api/v1/internal/articles", json=body)
        self._learn_from_article_response(res)
        return res

    # -- kemampuan backend ----------------------------------------------
    def article_contract(self) -> dict[str, bool]:
        """Field kontrak pasal mana yang benar-benar dipahami backend ini.

        Dua lapis, karena tidak satu pun bisa diandalkan sendirian:

        1. **Pra-terbang** — skema ``/openapi.json``. Tepat, tetapi backend
           produksi boleh mematikan dokumentasinya (``expose_api_docs=false``).
        2. **Dari jawabannya** — respons kontrak baru membawa ``updated_count``
           dan ``deleted_count``; yang lama hanya ``inserted_count``. Ini yang
           memperbaiki tebakan setelah batch pertama benar-benar terkirim.

        Selama belum pasti, pemanggil harus memilih jalur konservatif: lebih
        baik kehilangan fitur daripada menggandakan pasal diam-diam.
        """
        if self._contract is None:
            paksa = (self.s.article_contract or "auto").lower()
            if paksa in ("v2", "baru"):
                self._contract = dict(_CONTRACT_V2, terdeteksi=True, sumber="konfigurasi")
            elif paksa in ("v1", "lama"):
                self._contract = dict(_CONTRACT_V1, terdeteksi=True, sumber="konfigurasi")
            else:
                self._contract = self._probe_contract()
        return self._contract

    def _probe_contract(self) -> dict[str, bool]:
        try:
            spec = self._json("GET", "/openapi.json", retries=1)
        except BackendError as exc:
            log.info("skema OpenAPI backend tidak terbaca (%s) — kontrak pasal "
                     "dianggap lama sampai jawaban pertama membuktikan sebaliknya", exc.status)
            return dict(_CONTRACT_V1, terdeteksi=False, sumber="tidak terbaca")
        except Exception as exc:                                  # noqa: BLE001
            log.info("skema OpenAPI backend tidak terbaca (%s)", exc)
            return dict(_CONTRACT_V1, terdeteksi=False, sumber="tidak terbaca")
        skema = ((spec or {}).get("components") or {}).get("schemas") or {}
        chunk = (skema.get("ArticleChunkIn") or {}).get("properties") or {}
        bulk = (skema.get("BulkArticleIn") or {}).get("properties") or {}
        return {"page": "page" in chunk,
                "parent_order_index": "parent_order_index" in chunk,
                "replace_document_ids": "replace_document_ids" in bulk,
                "terdeteksi": True, "sumber": "openapi"}

    def _learn_from_article_response(self, res: dict[str, Any]) -> None:
        """Respons kontrak baru membawa ``updated_count``/``deleted_count``.

        Hanya menaikkan keyakinan, tidak pernah menurunkannya: respons yang
        tidak membawa kunci itu bisa saja datang dari proksi yang memangkas
        field, dan menurunkan status di tengah jalan akan membuat satu
        dokumen dikirim dengan dua aturan berbeda."""
        if not isinstance(res, dict) or self.s.article_contract not in (None, "", "auto"):
            return
        if "updated_count" in res or "deleted_count" in res:
            now = self._contract or {}
            if not all(now.get(k) for k in _CONTRACT_FIELDS):
                log.info("backend menjawab dengan kontrak pasal Langkah 13 — "
                         "halaman, hierarki ayat, dan ganti-bersih diaktifkan")
            self._contract = dict(_CONTRACT_V2, terdeteksi=True, sumber="jawaban backend")

    def requeue(self, document_id: int, reset_percobaan: bool = False) -> dict[str, Any]:
        """Kembalikan dokumen ke antrean ekstraksi.

        ``reset_percobaan`` menolkan jatah percobaan di backend. Tanpa itu,
        dokumen yang sudah tiga kali gagal langsung ditandai gagal lagi — jadi
        perbaikan pipeline tidak pernah sampai ke dokumen yang justru paling
        membutuhkannya.
        """
        sisipan = "?reset_percobaan=true" if reset_percobaan else ""
        return self._json("POST", f"/api/v1/internal/extraction/requeue/{document_id}{sisipan}")

    def patch_document_identity(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """``PATCH /internal/documents/identity`` — isi ``identity_key`` massal (Langkah 17).

        Satu permintaan menjalankan cek duplikat dan hitung ulang status versi per
        dokumen, jadi 500 item bisa memakan waktu: batas bacanya dilonggarkan seperti
        ``sync_relations``.
        """
        sambung, baca = self.s.request_timeout
        baca = None if baca is None else max(baca, 300.0)
        return self._json("PATCH", "/api/v1/internal/documents/identity", json=items,
                          timeout=(sambung, baca))

    def sync_relations(self, body: dict[str, Any]) -> dict[str, Any]:
        """``POST /internal/relations`` — graf relasi + status node (lihat ``bridge/relasi.py``)."""
        sambung, baca = self.s.request_timeout
        # Satu permintaan menghitung ulang status ratusan dokumen: beri waktu baca lega.
        baca = None if baca is None else max(baca, 300.0)
        return self._json("POST", "/api/v1/internal/relations", json=body,
                          timeout=(sambung, baca))

    def close(self) -> None:
        self.http.close()

    def __enter__(self) -> "BackendClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _detail(r: requests.Response) -> Any:
    try:
        body = r.json()
    except ValueError:
        return r.text[:300]
    return body.get("detail", body) if isinstance(body, dict) else body
