"""Kiriman graf relasi ke backend (``hero bridge relasi``, US-34 / #53)."""
from __future__ import annotations

import sqlite3

import pytest

from hero.bridge import relasi
from hero.graph.build import SCHEMA


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO graph_node(key, status, asal) VALUES (?, ?, 'register')",
        [("POJK|37|2017", "dicabut"), ("POJK|1|2026", "berlaku"),
         ("SEOJK|5|2020", "dicabut_sebagian"), ("PBI|1|1999", "unknown"),
         ("UU|4|2023", None)],
    )
    conn.executemany(
        "INSERT INTO graph_edge(src, dst, rel, sebagian, pasal_terkait, asal, bukti) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [("POJK|1|2026", "POJK|37|2017", "MENCABUT", 0, None, "jdih-riwayat", "x" * 3000),
         ("POJK|2|2026", "SEOJK|5|2020", "MENCABUT", 1, "Pasal 3", "dokumen-teks", "bukti"),
         ("POJK|1|2026", "UU|4|2023", "BERDASAR", 0, None, "dokumen-mengingat", None),
         ("POJK|1|2026", "POJK|1|2026", "MENGUBAH", 0, None, "dokumen-teks", None)],
    )
    return conn


def test_susun_payload_memetakan_ke_kontrak_backend():
    p = relasi.susun_payload(_conn())
    # BERDASAR dan relasi ke diri sendiri tidak dikirim
    assert [(r["src"], r["dst"], r["rel"], r["sebagian"]) for r in p.relations] == [
        ("POJK|1|2026", "POJK|37|2017", "mencabut", False),
        ("POJK|2|2026", "SEOJK|5|2020", "mencabut", True),
    ]
    assert len(p.relations[0]["bukti"]) == 2000
    assert p.relations[1]["pasal_terkait"] == "Pasal 3"
    nodes = {n["key"]: n["status"] for n in p.nodes}
    # dicabut_sebagian -> diubah (enum backend); unknown/kosong tidak dikirim
    assert nodes == {"POJK|37|2017": "dicabut", "POJK|1|2026": "berlaku",
                     "SEOJK|5|2020": "diubah"}
    assert p.status_dilewati == {"unknown": 1, "(kosong)": 1}
    assert p.body()["replace_all"] is True


def test_susun_payload_tanpa_graf_memberi_galat_jelas():
    with pytest.raises(RuntimeError, match="hero graph build"):
        relasi.susun_payload(sqlite3.connect(":memory:"))


class _Klien:
    def __init__(self):
        self.kiriman: list[dict] = []

    def sync_relations(self, body):
        self.kiriman.append(body)
        return {"inserted": len(body["relations"]), "updated": 0, "skipped": 0,
                "deleted": 0, "documents_status_changed": 1}


def test_kirim_satu_permintaan_dengan_replace_all():
    k = _Klien()
    res = relasi.kirim(k, relasi.susun_payload(_conn()))
    assert len(k.kiriman) == 1 and k.kiriman[0]["replace_all"] is True
    assert res["inserted"] == 2


def test_kirim_dipecah_tanpa_replace_all(monkeypatch):
    monkeypatch.setattr(relasi, "BATAS_PER_PERMINTAAN", 1)
    k = _Klien()
    res = relasi.kirim(k, relasi.susun_payload(_conn()))
    # replace_all pada potongan akan saling menghapus, jadi harus dimatikan
    assert all(b["replace_all"] is False for b in k.kiriman)
    assert len(k.kiriman) == 3 and res["dipecah"] is True
    assert res["inserted"] == 2
