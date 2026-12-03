"""Isi ``documents.identity_key`` backend dari identitas kanonik lapisan data.

Mengapa ini ada
---------------
``identity_key`` (``JENIS|NOMOR|TAHUN``) adalah satu-satunya tali yang
menyambungkan dokumen ke graf relasi: status "dicabut"/"diubah" dikirim per
kunci (``bridge/relasi.py``), duplikat identitas dicari per kunci, dan
harmonisasi memakai kunci yang sama untuk mengenali peraturan yang dirujuk
draft.

Backend hanya bisa *menebak* kunci untuk jenis OJK (``identity_service.
fallback_identity_key``: POJK, SEOJK, PADK, SEDK, PDK, KDK) dan sengaja tidak
menebak untuk jenis lain. Lapisan data tidak pernah mengirim ``kunci_identitas``
pada jalur ekstraksi, sehingga per 3 Des 2026 **567 dari 1.527 dokumen aktif
tidak punya kunci** — di antaranya 181 UU dan 170 PBI, yaitu justru peraturan
yang paling banyak dirujuk draft. Semua relasi ke dokumen itu diam-diam
terputus.

``hero.graph.identity.canonical_ref`` sudah tahu cara membaca nomor UU, PBI,
PADG, SK Direksi BI, Bapepam, dan PMK/KMK — termasuk perangkap seri Bank
Indonesia (``8/5/PBI/2006``: 8 adalah seri tahun, 5 nomornya). Perintah ini
memakai pembaca yang sama lalu mengirim hasilnya lewat
``PATCH /api/v1/internal/documents/identity`` (Langkah 17), yang juga
menjalankan ulang cek duplikat dan hitung ulang status versi.

Yang TIDAK dilakukan di sini
----------------------------
* Jenis peraturan yang salah label tidak diperbaiki (itu koreksi metadata,
  bukan identitas) — hanya dilaporkan di ``jenis_beda``.
* Kunci yang sudah ada tidak ditimpa, kecuali diminta ``--perbaiki-beda``:
  menimpa kunci berarti memindahkan dokumen di graf, dan itu harus disengaja.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

# Backend menerima maksimal 500 item per permintaan (internal.py).
BATAS_PER_PERMINTAAN = 500

DOC_SQL = """
SELECT d.id, d.regulation_type, d.regulation_number, d.regulation_year, d.identity_key,
       d.page_count, d.title
FROM documents d
WHERE d.is_active
  AND NOT d.is_attachment
  AND COALESCE(d.document_role, 'corpus_eksisting') <> 'draft_kajian'
ORDER BY d.id
"""


@dataclass
class LaporanIdentitas:
    """Apa yang akan dikirim, dan apa yang sengaja tidak."""

    isi: list[dict[str, Any]] = field(default_factory=list)          # kunci kosong → terisi
    beda: list[dict[str, Any]] = field(default_factory=list)         # kunci ada, berbeda
    sudah_sama: int = 0
    tak_terbaca: list[dict[str, Any]] = field(default_factory=list)  # nomor tak terbaca
    jenis_beda: list[dict[str, Any]] = field(default_factory=list)   # jenis ≠ kode di nomor

    def items(self, *, perbaiki_beda: bool = False) -> list[dict[str, Any]]:
        """Isi permintaan: hanya ``document_id`` + ``identity_key``.

        ``page_count`` sengaja tidak dikirim: endpoint yang sama bisa menimpanya,
        dan jumlah halaman di backend sudah benar sejak kontrak pasal Langkah 13.
        """
        dasar = [{"document_id": r["document_id"], "identity_key": r["identity_key"]}
                 for r in self.isi]
        if perbaiki_beda:
            dasar += [{"document_id": r["document_id"], "identity_key": r["terbaca"]}
                      for r in self.beda]
        return dasar

    def ringkas(self) -> dict[str, Any]:
        per_jenis: dict[str, int] = {}
        for r in self.isi:
            j = r["identity_key"].split("|")[0]
            per_jenis[j] = per_jenis.get(j, 0) + 1
        return {
            "akan_diisi": len(self.isi),
            "per_jenis": dict(sorted(per_jenis.items(), key=lambda kv: -kv[1])),
            "sudah_sama": self.sudah_sama,
            "kunci_berbeda": len(self.beda),
            "nomor_tak_terbaca": len(self.tak_terbaca),
            "jenis_beda_dengan_nomor": len(self.jenis_beda),
        }


def baca_dokumen(conn) -> list[dict[str, Any]]:
    """Dokumen aktif non-lampiran dari Postgres backend."""
    with conn.cursor() as cur:
        cur.execute(DOC_SQL)
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def _jenis_di_nomor(nomor: str | None) -> str | None:
    """Jenis yang tertulis DI DALAM nomor ("11/POJK.03/2022" → POJK), bila ada.

    Lebih dipercaya daripada kolom ``regulation_type``, yang pada 28 dokumen
    produksi tidak cocok dengan nomornya (nomor ``…/PBI/…`` berjenis SE).
    """
    from hero.graph.identity import canonical_ref

    ref = canonical_ref(nomor)
    return ref.jenis if ref else None


def susun_laporan(rows: Iterable[dict[str, Any]]) -> LaporanIdentitas:
    """Hitung identitas kanonik tiap dokumen; tidak menyentuh jaringan."""
    from hero.graph.identity import ref_for_record

    lap = LaporanIdentitas()
    for d in rows:
        doc_id = int(d["id"])
        nomor = d.get("regulation_number")
        jenis = d.get("regulation_type")
        tahun = d.get("regulation_year")
        ref = ref_for_record(jenis, nomor, tahun)
        dasar = {"document_id": doc_id, "jenis": jenis, "nomor": nomor, "tahun": tahun,
                 "judul": (d.get("title") or "")[:80]}
        kode = _jenis_di_nomor(nomor)
        if kode and jenis and kode.upper() != str(jenis).upper():
            lap.jenis_beda.append({**dasar, "jenis_di_nomor": kode})
        if ref is None:
            lap.tak_terbaca.append(dasar)
            continue
        lama = (d.get("identity_key") or "").strip()
        if not lama:
            lap.isi.append({**dasar, "identity_key": ref.key})
        elif lama == ref.key:
            lap.sudah_sama += 1
        else:
            lap.beda.append({**dasar, "identity_key_backend": lama, "terbaca": ref.key})
    return lap


def kirim(client, items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Kirim per potongan 500 dan jumlahkan hasilnya.

    Endpoint ini bukan ``replace_all``: memecah kiriman aman, tidak ada yang
    saling menghapus (berbeda dari ``bridge/relasi.py``).
    """
    total: dict[str, Any] = {"updated": 0, "not_found": [], "duplicates": 0, "permintaan": 0}
    for i in range(0, len(items), BATAS_PER_PERMINTAAN):
        res = client.patch_document_identity(list(items[i:i + BATAS_PER_PERMINTAAN])) or {}
        total["permintaan"] += 1
        total["updated"] += int(res.get("updated", 0) or 0)
        total["not_found"] += list(res.get("not_found") or [])
        total["duplicates"] += len(res.get("duplicates") or [])
    return total
