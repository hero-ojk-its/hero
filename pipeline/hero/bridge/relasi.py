"""Kirim graf relasi peraturan ke backend (``POST /api/v1/internal/relations``).

Mengapa ini ada
---------------
Graf relasi (``hero graph build``) sudah tahu peraturan mana yang dicabut atau
diubah — dari riwayat JDIH dan dari teks dokumen ("… dicabut dan dinyatakan
tidak berlaku"). Tetapi sampai 1 Des 2026 tidak ada yang mengirimnya ke backend,
sehingga backend menentukan status hanya dari tanggal berlaku: 362 dokumen yang
menurut graf sudah dicabut/diubah tampil "berlaku" di layar (US-34, #53).

Kontrak (``backend/app/routers/internal.py`` ``SyncRelationsIn``)
-----------------------------------------------------------------
* ``relations``: ``src`` mencabut/mengubah ``dst`` (kunci ``JENIS|NOMOR|TAHUN``,
  sama dengan ``documents.identity_key``), ``sebagian``, ``pasal_terkait``,
  ``asal``, ``bukti``. Maksimal 5000 per permintaan.
* ``nodes``: status per kunci — hanya ``berlaku``/``diubah``/``dicabut`` yang
  dikenal backend. ``dicabut_sebagian`` dipetakan ke ``diubah`` (backend belum
  punya enumnya; maknanya sama bagi pengguna: sebagian pasal tidak berlaku).
* ``replace_all=True``: relasi yang tidak lagi ada di graf ikut dihapus, jadi
  graf adalah satu-satunya sumber kebenaran relasi di backend.

Relasi ``BERDASAR`` (dasar hukum "Mengingat") tidak dikirim: ia tidak mengubah
status keberlakuan.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

BATAS_PER_PERMINTAAN = 5000

_STATUS_KE_BACKEND = {
    "berlaku": "berlaku",
    "diubah": "diubah",
    "dicabut": "dicabut",
    "dicabut_sebagian": "diubah",
}
_REL_KE_BACKEND = {"MENCABUT": "mencabut", "MENGUBAH": "mengubah"}


@dataclass
class PayloadRelasi:
    relations: list[dict[str, Any]] = field(default_factory=list)
    nodes: list[dict[str, str]] = field(default_factory=list)
    status_dilewati: dict[str, int] = field(default_factory=dict)

    def body(self, replace_all: bool = True) -> dict[str, Any]:
        return {"relations": self.relations, "nodes": self.nodes, "replace_all": replace_all}

    def ringkas(self) -> dict[str, Any]:
        rel: dict[str, int] = {}
        for r in self.relations:
            k = r["rel"] + (" sebagian" if r["sebagian"] else "")
            rel[k] = rel.get(k, 0) + 1
        st: dict[str, int] = {}
        for n in self.nodes:
            st[n["status"]] = st.get(n["status"], 0) + 1
        return {"relasi": rel, "status_node": st, "status_dilewati": self.status_dilewati}


def _ada_tabel(conn: sqlite3.Connection, nama: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nama,)
    ).fetchone() is not None


def susun_payload(conn: sqlite3.Connection) -> PayloadRelasi:
    """Baca ``graph_edge``/``graph_node`` dari katalog dan susun isi permintaan."""
    if not (_ada_tabel(conn, "graph_edge") and _ada_tabel(conn, "graph_node")):
        raise RuntimeError("graf relasi belum dibangun — jalankan `hero graph build` dulu")

    p = PayloadRelasi()
    for src, dst, rel, sebagian, pasal, asal, bukti in conn.execute(
        "SELECT src, dst, rel, sebagian, pasal_terkait, asal, bukti FROM graph_edge "
        "WHERE rel IN ('MENCABUT', 'MENGUBAH') ORDER BY src, dst, rel"
    ):
        if not src or not dst or src == dst:
            continue
        p.relations.append({
            "src": src[:120],
            "dst": dst[:120],
            "rel": _REL_KE_BACKEND[rel],
            "sebagian": bool(sebagian),
            "pasal_terkait": pasal or None,
            "asal": asal or None,
            "bukti": (bukti or "")[:2000] or None,
        })

    for key, status in conn.execute("SELECT key, status FROM graph_node ORDER BY key"):
        if not key:
            continue
        st = _STATUS_KE_BACKEND.get((status or "").strip().lower())
        if st is None:
            label = status or "(kosong)"
            p.status_dilewati[label] = p.status_dilewati.get(label, 0) + 1
            continue
        p.nodes.append({"key": key[:120], "status": st})
    return p


def kirim(client, payload: PayloadRelasi, *, replace_all: bool = True) -> dict[str, Any]:
    """Kirim dalam SATU permintaan.

    ``replace_all`` menghapus relasi yang tidak ada di permintaan itu, jadi
    memecah kiriman akan saling menghapus. Bila graf melampaui batas backend,
    kirim tanpa ``replace_all`` per potongan dan laporkan, jangan diam-diam.
    """
    if len(payload.relations) <= BATAS_PER_PERMINTAAN and len(payload.nodes) <= BATAS_PER_PERMINTAAN:
        return client.sync_relations(payload.body(replace_all=replace_all))

    total = {"inserted": 0, "updated": 0, "skipped": 0, "deleted": 0,
             "documents_status_changed": 0, "dipecah": True}
    n = max(len(payload.relations), len(payload.nodes))
    for i in range(0, n, BATAS_PER_PERMINTAAN):
        part = {
            "relations": payload.relations[i:i + BATAS_PER_PERMINTAAN],
            "nodes": payload.nodes[i:i + BATAS_PER_PERMINTAAN],
            "replace_all": False,
        }
        res = client.sync_relations(part) or {}
        for k in ("inserted", "updated", "skipped", "deleted", "documents_status_changed"):
            total[k] += int(res.get(k, 0) or 0)
    return total
