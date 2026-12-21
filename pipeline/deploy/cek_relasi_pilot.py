"""Diagnosa BACA-SAJA relasi pilot #313/#1445: backend vs katalog vs graf (QA 21 Des).

Jalankan dari /opt/hero dengan env yang sama seperti `hero bridge …`:
    .venv/bin/python cek_relasi_pilot.py data/hero_catalog.db 313 1445 376 406 373 900 790

Katalog dibuka mode=ro dan sesi Postgres diset read only; tidak ada yang ditulis.
"""
import sqlite3
import sys

from hero.graph.identity import ref_for_record

KOLOM = "id, regulation_type, regulation_number, regulation_year, identity_key, is_active, file_hash, title"


def kunci(jenis, nomor, tahun):
    ref = ref_for_record(jenis, nomor, tahun)
    return ref.key if ref else None


def cek_katalog(cat, sha, kunci_dicari):
    print("\n== KATALOG: baris ber-sha sama ATAU berkunci sama ==")
    for r in cat.execute("SELECT doc_id, sha256, doc_type, number, year, status, reg_status, title FROM documents"):
        k = kunci(r["doc_type"], r["number"], r["year"])
        if r["sha256"] in sha or k in kunci_dicari:
            print(f"  {r['doc_id']} sha={r['sha256'][:12]} pemilik_sha={sha.get(r['sha256'], '-')} kunci={k} "
                  f"nomor={r['number']} tahun={r['year']} {r['status']}/{r['reg_status']} | {(r['title'] or '')[:70]}")
    print("\n== REGISTER (inventory) berkunci sama ==")
    for r in cat.execute("SELECT source, doc_type, number, year, status, doc_id, title FROM inventory"):
        k = kunci(r["doc_type"], r["number"], r["year"])
        if k in kunci_dicari:
            print(f"  {r['source']} kunci={k} nomor={r['number']} status={r['status']} doc={r['doc_id']} | "
                  f"{(r['title'] or '')[:70]}")
    print("\n== GRAF ==")
    for k in sorted(kunci_dicari):
        for n in cat.execute("SELECT key, status, status_asal, doc_id, status_bukti FROM graph_node "
                             "WHERE key = ? OR key LIKE ? || '~%'", (k, k)):
            print("  node", tuple(n))
        for e in cat.execute("SELECT src, rel, dst, sebagian, asal, bukti FROM graph_edge WHERE rel <> 'BERDASAR' "
                             "AND (src = ? OR dst = ? OR src LIKE ? || '~%')", (k, k, k)):
            print("  tepi", tuple(e))


def main(db, ids):
    from hero.bridge import pg

    conn = pg.connect(None)
    try:
        with conn.cursor() as cur:
            cur.execute("SET default_transaction_read_only = on")
            conn.commit()
            cur.execute(f"SELECT {KOLOM} FROM documents WHERE id = ANY(%s) ORDER BY id", (ids,))
            docs = cur.fetchall()
            sha, dicari = {}, {"POJK|10|2017", "POJK|1|2017"}
            print("== BACKEND ==")
            for i, jenis, nomor, tahun, ik, aktif, h, judul in docs:
                k = kunci(jenis, nomor, tahun)
                sha[h] = i
                dicari |= {x for x in (k, ik) if x}
                print(f"  #{i} {'SAMA' if k == ik else 'BEDA'} identity_key={ik} terbaca={k} nomor={nomor} "
                      f"tahun={tahun} aktif={aktif} sha={(h or '')[:12]} | {(judul or '')[:70]}")
            cur.execute("SELECT source_key, relation, target_key, partial, origin FROM document_relations "
                        "WHERE source_key = ANY(%s) OR target_key = ANY(%s)", (list(dicari), list(dicari)))
            print("\n== RELASI DI BACKEND ==")
            for r in cur.fetchall():
                print("  ", r)
    finally:
        conn.close()
    cat = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cat.row_factory = sqlite3.Row
    cek_katalog(cat, sha, dicari)


if __name__ == "__main__":
    main(sys.argv[1], [int(x) for x in sys.argv[2:]])
