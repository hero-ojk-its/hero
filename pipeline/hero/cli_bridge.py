"""Perintah ``hero bridge …`` — mengoperasikan jembatan ke backend tim.

Dipisah dari ``cli.py`` seperti ``cli_data.py``: satu alur kerja, satu berkas.
Didaftarkan pada aplikasi utama di ``cli.py``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from hero.config import load_settings

console = Console()
bridge_app = typer.Typer(help="Jembatan ke backend tim: pindai (push), ekstraksi, sinkron, layanan.")
CONFIG_OPT = typer.Option("config/sources.yaml", "--config", "-c")


def _ctx(config: Path, **overrides):
    from hero.bridge.config import load_bridge_settings

    settings = load_settings(config)
    bridge = load_bridge_settings(config, **overrides)
    return settings, bridge


def _say(msg: str) -> None:
    console.print(f"[dim]{msg}[/]")


# ---------------------------------------------------------------------------
@bridge_app.command("status")
def status(
    config: Path = CONFIG_OPT,
    json_out: Optional[Path] = typer.Option(None, "--json"),
) -> None:
    """Apa yang tersambung, apa yang belum, dan apa langkah berikutnya."""
    from hero.bridge.client import BackendClient, BackendError
    from hero.bridge.state import BridgeState, default_path

    settings, bridge = _ctx(config)
    out: dict = {"konfigurasi": bridge.redacted()}

    t = Table(title="Jembatan HERO ↔ backend", header_style="bold cyan", show_lines=False)
    t.add_column("Bagian")
    t.add_column("Keadaan")
    for k, v in bridge.redacted().items():
        t.add_row(k, str(v))

    client = BackendClient(bridge)
    try:
        health = client.health()
        out["backend"] = health
        t.add_row("backend /health", f"{health.get('status')} · db {health.get('database')} · "
                                     f"migrasi {'ok' if health.get('migrations_up_to_date') else 'belum'} · "
                                     f"crawler {health.get('crawler_backend')}")
        crawler = health.get("crawler_backend")
        if crawler == "push":
            t.add_row("pindai", "backend mode push — jalankan 'hero bridge pindai --loop'")
        else:
            t.add_row("pindai", f"backend memakai crawler '{crawler}' untuk semua sumber "
                                f"(JDIH, ojk.go.id, OneDrive, folder); 'hero bridge pindai' tidak perlu")
    except BackendError as exc:
        out["backend"] = {"galat": str(exc)}
        t.add_row("backend /health", f"[red]{escape(str(exc))}[/]")
    try:
        ok = client.ping_internal()
        out["kunci_internal"] = ok
        t.add_row("kunci API internal", "[green]diterima[/]" if ok else "[red]ditolak (401)[/]")
    except BackendError as exc:
        out["kunci_internal"] = f"galat: {exc}"
        t.add_row("kunci API internal", f"[red]{escape(str(exc))}[/]")

    # Kontrak pasal menentukan apakah halaman, hierarki ayat, dan ganti-bersih
    # benar-benar sampai. Backend lama mengabaikannya tanpa bersuara, jadi ini
    # satu-satunya cara melihatnya sebelum menjalankan ekstraksi massal.
    try:
        kontrak = client.article_contract()
        out["kontrak_pasal"] = kontrak
        punya = [n for n in ("page", "parent_order_index", "replace_document_ids")
                 if kontrak.get(n)]
        if len(punya) == 3:
            t.add_row("kontrak pasal", f"[green]Langkah 13[/] — halaman, hierarki ayat, "
                                       f"ganti-bersih (sumber: {kontrak.get('sumber')})")
        elif not kontrak.get("terdeteksi"):
            t.add_row("kontrak pasal", "[yellow]belum terdeteksi[/] — /openapi.json tidak terbaca. "
                                       "Jalur aman dipakai (tanpa halaman & ganti-bersih); setel "
                                       "bridge.article_contract: v2 bila backend sudah dimigrasi")
        else:
            t.add_row("kontrak pasal", f"[yellow]lama[/] — hanya {', '.join(punya) or 'tanpa field baru'}; "
                                       f"halaman disimpan di buku besar lokal saja")
    except BackendError as exc:
        out["kontrak_pasal"] = {"galat": str(exc)}
        t.add_row("kontrak pasal", f"[red]{escape(str(exc))}[/]")
    client.close()

    st = BridgeState(default_path(settings))
    summ = st.summary()
    peta = len(st.doc_map())
    st.close()
    out["buku_besar"] = summ | {"dokumen_terpeta": peta}
    t.add_row("buku besar worker", f"{summ['ekstraksi']} · pasal terkirim {summ['pasal_terkirim']} · "
                                   f"vektor {summ['vektor_terkirim']} · halaman pasal "
                                   f"{summ['halaman_pasal_tercatat']}")
    t.add_row("cermin korpus", f"{peta} dokumen backend terpeta ke katalog")

    try:
        from hero.bridge import pg

        conn = pg.connect()
        out["postgres"] = {"server": pg.server_version(conn),
                           "dimensi_kolom": pg.embedding_dim(conn),
                           **pg.articles_stats(conn)}
        conn.close()
        p = out["postgres"]
        t.add_row("pgvector", f"{p['server']} · pasal {p['pasal']} "
                              f"({p['berembedding']} berembedding) · kolom {p['dimensi_kolom']} dim · "
                              f"{p['ukuran_mb']} MB")
    except Exception as exc:                                      # noqa: BLE001
        out["postgres"] = {"galat": str(exc)}
        t.add_row("pgvector", f"[yellow]tidak diperiksa: {escape(str(exc))}[/]")

    console.print(t)
    if json_out:
        json_out.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        console.print(f"[green]JSON ditulis:[/] {json_out}")


# ---------------------------------------------------------------------------
@bridge_app.command("pindai")
def pindai(
    loop: bool = typer.Option(False, "--loop", help="Terus polling (untuk systemd service)."),
    batch: Optional[int] = typer.Option(None, "--batch", help="Jumlah batch sebelum berhenti."),
    limit: Optional[int] = typer.Option(None, "--limit", help="Sesi diklaim per putaran (1-5)."),
    tanpa_ukuran: bool = typer.Option(False, "--tanpa-ukuran",
                                      help="Lewati probe HEAD ukuran berkas (lebih cepat)."),
    maks_kandidat: Optional[int] = typer.Option(
        None, "--maks-kandidat",
        help="Batas kandidat per sesi (anggaran kesopanan scraping; 0 = ikuti backend)."),
    config: Path = CONFIG_OPT,
) -> None:
    """Layani sesi pemindaian backend dengan adapter HERO (JDIH, postback OJK, dsb.)."""
    from hero.bridge.scan_worker import ScanWorker

    cap = None if maks_kandidat is None else (maks_kandidat or None)
    settings, bridge = _ctx(config, claim_scans=limit)
    if maks_kandidat is not None:
        bridge.max_candidates_cap = cap
    w = ScanWorker(settings, bridge, probe_sizes=not tanpa_ukuran)
    try:
        outs = (w.run_forever(max_batches=batch, progress=_say) if loop
                else w.run_once(progress=_say))
    finally:
        w.close()
    if not outs:
        console.print("[dim]tidak ada sesi pemindaian di antrian.[/]")
        return
    for o in outs:
        console.print(("[green]✓[/] " if o.status == "selesai" else "[red]✗[/] ") + o.line())
        for e in o.errors[:5]:
            console.print(f"    [yellow]•[/] {e}")


# ---------------------------------------------------------------------------
@bridge_app.command("ekstraksi")
def ekstraksi(
    loop: bool = typer.Option(False, "--loop", help="Terus polling (untuk systemd service)."),
    batch: Optional[int] = typer.Option(None, "--batch", help="Jumlah batch sebelum berhenti."),
    limit: Optional[int] = typer.Option(None, "--limit", help="Dokumen diklaim per putaran (1-50)."),
    embedder: Optional[str] = typer.Option(None, "--embedder", help="lsa | semantic | none."),
    workers: Optional[int] = typer.Option(None, "--workers", "-w", min=1,
                                          help="Dokumen diekstraksi bersamaan (bawaan: bridge.extract_workers)."),
    config: Path = CONFIG_OPT,
) -> None:
    """Ambil antrian ekstraksi backend: OCR → metadata → pasal → vektor → kirim balik."""
    from hero.bridge.extract_worker import ExtractionWorker

    settings, bridge = _ctx(config, claim_documents=limit, embedder=embedder,
                            extract_workers=workers)
    w = ExtractionWorker(settings, bridge)
    try:
        rep = (w.run_forever(max_batches=batch, progress=_say) if loop
               else w.run_once(progress=_say))
    finally:
        w.close()
    d = rep.as_dict()
    if not rep.claimed:
        console.print("[dim]antrian ekstraksi kosong.[/]")
        return
    console.print(f"[bold]{d['diklaim']} dokumen[/] · {d['per_status']} · "
                  f"{d['pasal']} pasal · {d['vektor']} vektor · {d['detik']} s")


# ---------------------------------------------------------------------------
@bridge_app.command("ulang-ekstraksi")
def ulang_ekstraksi(
    dokumen: Optional[list[int]] = typer.Option(None, "--dokumen", "-d",
                                                help="ID dokumen backend (boleh berulang)."),
    semua: bool = typer.Option(False, "--semua",
                               help="Semua dokumen yang pernah selesai diekstraksi di worker ini."),
    sebelum: Optional[str] = typer.Option(
        None, "--sebelum", help="Pilih dari Postgres: dokumen terakhir diekstraksi SEBELUM waktu ini "
                                "(ISO, mis. 2026-11-10T12:00; waktu kode baru dipasang)."),
    tanpa_tanggal: bool = typer.Option(False, "--tanpa-tanggal",
                                       help="Dengan --sebelum: hanya dokumen yang tanggal berlakunya masih kosong."),
    jenis: Optional[list[str]] = typer.Option(None, "--jenis", help="Dengan --sebelum: jenis peraturan (KEPDK, SEOJK, …)."),
    maks: int = typer.Option(100, "--maks", min=1, help="Dengan --sebelum: batas dokumen per jalan (per batch)."),
    tanpa_reset: bool = typer.Option(
        False, "--tanpa-reset",
        help="Jangan nolkan jatah percobaan ekstraksi di backend (bawaan: dinolkan, "
             "karena antre-ulang dipakai sesudah pipeline diperbaiki)."),
    yakin: bool = typer.Option(False, "--yakin", help="Jalankan; tanpa ini hanya menampilkan rencana."),
    config: Path = CONFIG_OPT,
) -> None:
    """Antre-ulang dokumen lama agar pasalnya dikirim lagi lengkap dengan halaman PDF.

    Untuk dokumen yang diekstraksi sebelum kontrak pasal Langkah 13 (halaman belum
    tersimpan di backend). Pasal diganti-bersih, bukan digandakan. Lalu jalankan
    `hero bridge ekstraksi --loop` seperti biasa."""
    from hero.bridge.client import BackendClient, BackendError
    from hero.bridge.state import BridgeState, default_path

    if not dokumen and not semua and not sebelum:
        console.print("[red]sebutkan --dokumen ID, --semua, atau --sebelum WAKTU[/]")
        raise typer.Exit(2)
    settings, bridge = _ctx(config)
    st = BridgeState(default_path(settings))
    try:
        if sebelum:
            from datetime import datetime

            from hero.bridge.sync import id_dokumen_untuk_ulang

            ids = id_dokumen_untuk_ulang(sebelum=datetime.fromisoformat(sebelum), tanpa_tanggal=tanpa_tanggal,
                                         jenis=jenis or (), maks=maks)
        else:
            ids = sorted(set(dokumen or [])) if dokumen else st.dokumen_selesai()
        console.print(f"{len(ids)} dokumen akan diantre ulang"
                      + ("" if yakin else " [dim](rencana saja; tambahkan --yakin)[/]"))
        if not yakin or not ids:
            return
        ok = 0
        with BackendClient(bridge) as c:
            for i in ids:
                try:
                    c.requeue(i, reset_percobaan=not tanpa_reset)
                except BackendError as exc:
                    console.print(f"[yellow]•[/] dokumen {i}: {exc}")
                    continue
                st.lupakan_kiriman([i])
                ok += 1
        console.print(f"[green]✓[/] {ok} dokumen kembali ke antrean ekstraksi")
    finally:
        st.close()


# ---------------------------------------------------------------------------
@bridge_app.command("sinkron")
def sinkron(
    dokumen: Optional[list[int]] = typer.Option(None, "--dokumen", "-d",
                                                help="ID dokumen backend tertentu (boleh berulang)."),
    limit: Optional[int] = typer.Option(None, "--limit", help="Batas jumlah dokumen."),
    tanpa_draft: bool = typer.Option(False, "--tanpa-draft", help="Lewati dokumen draft_kajian."),
    vektor: bool = typer.Option(False, "--vektor", help="Bangun ulang indeks vektor setelah sinkron."),
    analisa: bool = typer.Option(False, "--analisa", help="Jalankan analisa Fase 2 untuk semua dokumen."),
    tanpa_graf: bool = typer.Option(False, "--tanpa-graf",
                                    help="Jangan bangun ulang graf relasi peraturan."),
    config: Path = CONFIG_OPT,
) -> None:
    """Cermin korpus backend (dokumen + pasal) ke katalog, agar mesin analisa bisa bekerja."""
    import sqlite3

    from hero.bridge.sync import mirror

    settings, bridge = _ctx(config)
    rep = mirror(settings, limit=limit, document_ids=dokumen or None,
                 include_drafts=not tanpa_draft, progress=_say)
    d = rep.as_dict()
    console.print(f"[green]Cermin:[/] {d['dokumen']} dokumen ({d['draft']} draft) · "
                  f"{d['pasal']} pasal · halaman pasal terisi {d['halaman_pasal_terisi']}, "
                  f"kosong {d['halaman_pasal_kosong']} · {d['detik']} s")
    if d["dilewati_tanpa_teks"]:
        console.print(f"[yellow]{d['dilewati_tanpa_teks']} dokumen dilewati[/] "
                      f"(belum punya teks maupun pasal — belum diekstraksi)")
    for g in d["galat"]:
        console.print(f"  [yellow]•[/] {escape(str(g))}")
    if d["halaman_pasal_kosong"]:
        if d.get("halaman_dari_backend"):
            console.print("[dim]Halaman pasal kosong = pasal itu diekstraksi sebelum backend punya "
                          "kolom halaman (atau oleh worker tanpa kontrak Langkah 13). Ekstraksi "
                          "ulang dokumennya akan mengisinya.[/]")
        else:
            console.print("[dim]Halaman pasal kosong = backend ini belum punya kolom halaman di "
                          "tabel articles, jadi hanya pasal yang diekstraksi worker ini (tercatat "
                          "di buku besar lokal) yang punya nomor halaman. Jalankan migrasi backend "
                          "ke revisi kontrak pasal Langkah 13.[/]")

    # Graf relasi dibangun ulang secara default: harmonisasi memakainya untuk
    # menjawab "peraturan yang dirujuk draft ini masih berlaku atau sudah
    # dicabut?" (FR-HRM-03/04). Tanpa graf, status rujukan jadi tidak diketahui.
    if not tanpa_graf:
        import sqlite3 as _sq

        from hero.graph.build import build_graph

        with _sq.connect(settings.catalog_db) as conn:
            g = build_graph(conn)
        console.print(f"[green]Graf:[/] {g}")

    if analisa:
        from hero.analysis import analyse_all

        with sqlite3.connect(settings.catalog_db) as conn:
            hasil = analyse_all(conn)
        console.print(f"[green]Analisa:[/] {len(hasil)} dokumen · "
                      f"{sum(len(a.poin) for a in hasil)} poin kunci")
    if vektor:
        from hero.vector import build_vectors

        res = build_vectors(settings, progress=_say)
        console.print(f"[green]Vektor:[/] {res['chunk']} potongan · {res['detik_total']} s")


# ---------------------------------------------------------------------------
@bridge_app.command("identitas")
def identitas(
    kering: bool = typer.Option(False, "--kering",
                                help="Tampilkan apa yang akan dikirim, tanpa mengirim."),
    perbaiki_beda: bool = typer.Option(False, "--perbaiki-beda",
                                       help="Timpa kunci yang berbeda dari yang terbaca "
                                            "(memindahkan dokumen di graf — pakai sengaja)."),
    tulis_jenis_beda: Optional[Path] = typer.Option(
        None, "--tulis-jenis-beda",
        help="Tulis ID dokumen yang jenisnya tak cocok dengan nomornya ke berkas "
             "(satu per baris), untuk diantre ulang ekstraksinya."),
    dsn: str = typer.Option(None, "--dsn", help="DSN Postgres backend; kosong = dari env."),
    config: Path = CONFIG_OPT,
) -> None:
    """Isi `identity_key` backend untuk jenis yang backend tak bisa tebak (UU, PBI, dst).

    Tanpa kunci ini, status dicabut/diubah dan rujukan draft ke peraturan itu tidak
    pernah tersambung — 567 dokumen aktif per 3 Des 2026. Jalankan `--kering` dulu,
    lalu `hero bridge relasi` sesudahnya agar statusnya ikut dihitung ulang.
    """
    from hero.bridge import pg
    from hero.bridge.client import BackendClient
    from hero.bridge.identitas import baca_dokumen, kirim, susun_laporan

    settings, bridge = _ctx(config)
    conn = pg.connect(dsn)
    try:
        rows = baca_dokumen(conn)
    finally:
        conn.close()
    lap = susun_laporan(rows)
    console.print(f"[green]Dokumen dibaca:[/] {len(rows)}")
    console.print(json.dumps(lap.ringkas(), ensure_ascii=False, indent=2))
    for r in lap.beda[:10]:
        console.print(f"[yellow]beda:[/] #{r['document_id']} backend {r['identity_key_backend']} "
                      f"≠ terbaca {r['terbaca']} ({r['nomor']})")
    for r in lap.jenis_beda[:10]:
        console.print(f"[yellow]jenis:[/] #{r['document_id']} tersimpan {r['jenis']} "
                      f"≠ di nomor {r['jenis_di_nomor']} ({r['nomor']})")
    for r in lap.tak_terbaca[:10]:
        console.print(f"[red]nomor tak terbaca:[/] #{r['document_id']} "
                      f"{r['jenis']} {r['nomor']} {r['tahun']}")
    if tulis_jenis_beda and lap.jenis_beda:
        # Jenis TIDAK diperbaiki dari sini: koreksinya ada di ekstraksi (kode jenis
        # sudah diselaraskan dengan nomor), jadi yang berguna adalah daftar ID-nya.
        tulis_jenis_beda.write_text(
            "\n".join(str(r["document_id"]) for r in lap.jenis_beda) + "\n", encoding="utf-8")
        console.print(f"[cyan]{len(lap.jenis_beda)} ID jenis-beda ditulis ke {tulis_jenis_beda}[/] "
                      "— antre ulang ekstraksinya dulu (jenis dibaca ulang dari nomor), "
                      "lalu jalankan perintah ini lagi.")
    items = lap.items(perbaiki_beda=perbaiki_beda)
    if not items:
        console.print("[green]Tidak ada yang perlu diisi.[/]")
        return
    if kering:
        console.print(f"[yellow]--kering: {len(items)} item TIDAK dikirim.[/]")
        return
    with BackendClient(bridge) as client:
        res = kirim(client, items)
    console.print(f"[green]Backend:[/] {json.dumps(res, ensure_ascii=False)}")
    console.print("[cyan]Lanjutkan dengan `hero bridge relasi` agar status keberlakuan "
                  "dihitung ulang memakai kunci yang baru terisi.[/]")


# ---------------------------------------------------------------------------
@bridge_app.command("relasi")
def relasi(
    kering: bool = typer.Option(False, "--kering",
                                help="Tampilkan apa yang akan dikirim, tanpa mengirim."),
    bangun_graf: bool = typer.Option(True, "--bangun-graf/--tanpa-bangun-graf",
                                     help="Bangun ulang graf dari katalog sebelum mengirim."),
    config: Path = CONFIG_OPT,
) -> None:
    """Kirim graf relasi mencabut/mengubah + status per peraturan ke backend (US-34, #53).

    Tanpa ini backend hanya menebak status dari tanggal berlaku, sehingga
    peraturan yang sudah dicabut tampil "berlaku".
    """
    import sqlite3 as _sq

    from hero.bridge.client import BackendClient
    from hero.bridge.relasi import kirim, susun_payload

    settings, bridge = _ctx(config)
    with _sq.connect(settings.catalog_db) as conn:
        if bangun_graf:
            from hero.graph.build import build_graph

            console.print(f"[green]Graf:[/] {build_graph(conn)}")
        payload = susun_payload(conn)
    console.print(f"[green]Akan dikirim:[/] {len(payload.relations)} relasi · "
                  f"{len(payload.nodes)} status node")
    console.print(json.dumps(payload.ringkas(), ensure_ascii=False))
    if kering:
        console.print("[yellow]--kering: tidak ada yang dikirim.[/]")
        return
    with BackendClient(bridge) as client:
        res = kirim(client, payload)
    console.print(f"[green]Backend:[/] {json.dumps(res, ensure_ascii=False)}")


# ---------------------------------------------------------------------------
@bridge_app.command("vektor-isi")
def vektor_isi(
    apply: bool = typer.Option(False, "--apply", help="Tulis ke Postgres (tanpa ini: uji coba)."),
    limit: int = typer.Option(1000, "--limit", help="Maksimum pasal per jalan."),
    dokumen: Optional[list[int]] = typer.Option(None, "--dokumen", "-d"),
    ulang: bool = typer.Option(False, "--ulang",
                               help="Kosongkan semua vektor dulu (wajib saat GANTI model)."),
    embedder: Optional[str] = typer.Option(None, "--embedder", help="lsa | semantic."),
    config: Path = CONFIG_OPT,
) -> None:
    """Isi kolom articles.embedding backend untuk pasal yang belum punya vektor."""
    from hero.bridge.vectorize import backfill

    settings, bridge = _ctx(config, embedder=embedder)
    rep = backfill(settings, bridge, limit=limit, document_ids=dokumen or None,
                   apply=apply, reset=ulang, progress=_say)
    d = rep.as_dict()
    console.print(f"{'[yellow]UJI COBA[/] ' if rep.uji_coba else ''}"
                  f"kandidat {d['kandidat']} · diembed {d['diembed']} · ditulis {d['ditulis']} · "
                  f"model {d['embedder']} ({d['dimensi_model']} dim → kolom {d['dimensi_kolom']}) · "
                  f"{d['detik']} s")
    for g in rep.galat:
        console.print(f"  [red]•[/] {escape(str(g))}")
    if rep.uji_coba and rep.diembed:
        console.print("[dim]Tambahkan --apply untuk menuliskannya.[/]")


# ---------------------------------------------------------------------------
@bridge_app.command("serve")
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8100, "--port"),
    cors: str = typer.Option("*", "--cors", help="Asal yang diizinkan, dipisah koma."),
    reload: bool = typer.Option(False, "--reload"),
    config: Path = CONFIG_OPT,
) -> None:
    """Jalankan layanan analisa & harmonisasi (dipasang sebagai /api/v1/ml/*)."""
    import os

    import uvicorn

    os.environ["HERO_CONFIG"] = str(config)
    os.environ["HERO_ML_CORS"] = cors
    console.print(f"[green]Layanan analisa[/] http://{host}:{port}/docs "
                  f"→ pasang di /api/v1/ml/* lewat reverse proxy")
    uvicorn.run("hero.bridge.ml_api:app_from_env", factory=True, host=host, port=port, reload=reload)


# ---------------------------------------------------------------------------
@bridge_app.command("sekali")
def sekali(
    config: Path = CONFIG_OPT,
    lewati_pindai: bool = typer.Option(False, "--lewati-pindai"),
) -> None:
    """Satu putaran lengkap: pindai → ekstraksi → sinkron. Dipakai systemd timer."""
    from hero.bridge.extract_worker import ExtractionWorker
    from hero.bridge.scan_worker import ScanWorker
    from hero.bridge.sync import mirror

    settings, bridge = _ctx(config)
    if not lewati_pindai:
        w = ScanWorker(settings, bridge)
        try:
            for o in w.run_once(progress=_say):
                console.print(o.line())
        finally:
            w.close()
    e = ExtractionWorker(settings, bridge)
    try:
        total = 0
        while True:
            rep = e.run_once(progress=_say)
            total += rep.claimed
            if not rep.claimed:
                break
        console.print(f"[green]Ekstraksi:[/] {total} dokumen diproses")
    finally:
        e.close()
    try:
        import sqlite3 as _sq

        from hero.graph.build import build_graph

        rep = mirror(settings, progress=_say)
        with _sq.connect(settings.catalog_db) as conn:
            build_graph(conn)
        console.print(f"[green]Cermin:[/] {rep.dokumen} dokumen · {rep.pasal} pasal")
    except Exception as exc:                                      # noqa: BLE001
        console.print(f"[yellow]Sinkron dilewati:[/] {escape(str(exc))}")
        return
    # Status keberlakuan backend mengikuti graf (US-34). Gagal di sini tidak
    # boleh menghentikan putaran timer — cukup dilaporkan.
    try:
        from hero.bridge.client import BackendClient
        from hero.bridge.relasi import kirim, susun_payload

        with _sq.connect(settings.catalog_db) as conn:
            payload = susun_payload(conn)
        with BackendClient(bridge) as client:
            res = kirim(client, payload)
        console.print(f"[green]Relasi:[/] {len(payload.relations)} dikirim · "
                      f"status berubah {res.get('documents_status_changed', 0)}")
    except Exception as exc:                                      # noqa: BLE001
        console.print(f"[yellow]Kirim relasi dilewati:[/] {escape(str(exc))}")
