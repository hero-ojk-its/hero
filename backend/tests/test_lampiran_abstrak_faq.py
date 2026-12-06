"""
tests/test_lampiran_abstrak_faq.py
Temuan UAT No 36 + staging 5 Des 2026 (kelompok #355 POJK 20/2025, #1541 SEOJK 9/SEOJK.03/2015):
- Pencentangan awal: kandidat baru abstrak/faq/lampiran/non_regulasi tidak dicentang otomatis.
- Tarik ke KB: doc_kind abstrak/faq/lampiran -> LAMPIRAN dokumen induk (bukan "duplikat identitas").
- scripts/pulihkan_lampiran_duplikat.py: dry-run READ ONLY, --terapkan hanya memulihkan yang jelas.
Data rekaan.
"""
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.crawlers.base import FetchedFile
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import (
    JenisSumber,
    KlasifikasiAkses,
    PeranDokumen,
    StatusKandidat,
    StatusKeberlakuan,
    StatusPemrosesan,
    StatusPindai,
)
from app.models.scan_candidate import ScanCandidate
from app.models.scan_session import ScanSession
from app.models.scraping_source import ScrapingSource
from app.services.audit_service import ACTIVATE_DOCUMENT, DUPLICATE_IDENTITY_DETECTED
from app.services.ingest_service import IngestItem, IngestOptions, IngestService
from app.services.scan_service import centang_awal
from scripts import pulihkan_lampiran_duplikat as skrip
from tests.conftest import make_pdf

INTERNAL = {}


@pytest.fixture(autouse=True)
def _kunci(monkeypatch):
    INTERNAL["X-Internal-API-Key"] = settings.internal_api_key
    monkeypatch.setattr(settings, "crawl_allow_private_networks", True)


# ---------------------------------------------------------------------------
# A1. Pencentangan awal
# ---------------------------------------------------------------------------
def test_l01_centang_awal():
    assert centang_awal("utama") and centang_awal(None)
    assert not any(centang_awal(k) for k in ("abstrak", "faq", "lampiran", "non_regulasi"))


def _kandidat(client: TestClient, scan_id: int) -> dict:
    r = client.get(f"/api/v1/scans/{scan_id}/candidates?limit=200")
    assert r.status_code == 200, r.text
    return {c["filename"]: c for c in r.json()["items"]}


def test_l02_push_hanya_utama_tercentang(client: TestClient, db_session: Session, monkeypatch):
    """Perbandingan KB (_compare_candidates_with_kb) lewat mode push: hanya utama yang dicentang otomatis."""
    monkeypatch.setattr(settings, "crawler_backend", "push")
    src = client.post("/api/v1/scraping-sources/", json={
        "name": "Sumber Rekaan L02", "url": "https://ojk.go.id/rekaan-l02", "source_type": "situs_web"}).json()["id"]
    scan_id = client.post("/api/v1/scans/", json={"source_id": src}).json()["scan_id"]
    assert client.post("/api/v1/internal/scans/claim?limit=1", headers=INTERNAL).status_code == 200
    jenis = {"utama": "pojk-1-2026.pdf", "abstrak": "abstrak-pojk-1-2026.pdf", "faq": "faq-pojk-1-2026.pdf",
             "lampiran": "lampiran-pojk-1-2026.pdf", "non_regulasi": "nda-rekaan.pdf"}
    r = client.post(f"/api/v1/internal/scans/{scan_id}/candidates", headers=INTERNAL, json={
        "candidates": [{"url": f"https://ojk.go.id/rekaan-l02/{fn}", "filename": fn, "size_bytes": 1000 + i,
                        "found_on_page": "https://ojk.go.id/rekaan-l02", "depth": 1, "doc_kind": k}
                       for i, (k, fn) in enumerate(jenis.items())],
        "pages_visited": 1, "done": True})
    assert r.status_code == 200, r.text

    kand = _kandidat(client, scan_id)
    assert {fn: kand[fn]["selected"] for fn in jenis.values()} == {
        "pojk-1-2026.pdf": True, "abstrak-pojk-1-2026.pdf": False, "faq-pojk-1-2026.pdf": False,
        "lampiran-pojk-1-2026.pdf": False, "nda-rekaan.pdf": False}
    assert all(c["match_status"] == "baru" for c in kand.values())

    # select_all_new tetap sama
    assert client.patch(f"/api/v1/scans/{scan_id}/selection", json={"action": "select_all_new"}).status_code == 200
    assert {fn for fn, c in _kandidat(client, scan_id).items() if c["selected"]} == {"pojk-1-2026.pdf"}

    # action='set' tetap bisa mencentang abstrak secara manual
    id_abstrak = kand["abstrak-pojk-1-2026.pdf"]["id"]
    r = client.patch(f"/api/v1/scans/{scan_id}/selection",
                     json={"action": "set", "candidate_ids": [id_abstrak], "selected": True})
    assert r.status_code == 200, r.text
    assert _kandidat(client, scan_id)["abstrak-pojk-1-2026.pdf"]["selected"] is True


def test_l03_folder_lokal_hanya_utama_tercentang(client: TestClient, db_session: Session, tmp_path: Path, monkeypatch):
    """Cabang pemindaian folder lokal (pencentangan awal tersendiri di scan_service)."""
    akar = tmp_path / "akar"
    folder = akar / "regulasi"
    folder.mkdir(parents=True)
    monkeypatch.setattr(settings, "local_source_roots", str(akar))
    nama = ["POJK 3 Tahun 2026 Rekaan.pdf", "Abstrak POJK 3 Tahun 2026.pdf", "FAQ POJK 3 Tahun 2026.pdf",
            "Lampiran I POJK 3 Tahun 2026.pdf"]
    for n in nama:
        (folder / n).write_bytes(make_pdf(f"isi {n}"))
    src = client.post("/api/v1/scraping-sources/", json={
        "name": "Folder Rekaan L03", "url": str(folder), "source_type": "folder_lokal"}).json()["id"]
    r = client.post("/api/v1/scans/?wait=true", json={"source_id": src})
    assert r.status_code == 200, r.text
    kand = _kandidat(client, r.json()["id"])
    assert {n: (kand[n]["doc_kind"], kand[n]["selected"]) for n in nama} == {
        nama[0]: ("utama", True), nama[1]: ("abstrak", False), nama[2]: ("faq", False), nama[3]: ("lampiran", False)}


# ---------------------------------------------------------------------------
# A2/A3. Tarik ke KB
# ---------------------------------------------------------------------------
def _sesi(db: Session, baris) -> ScanSession:
    """Sesi siap_dipilih dengan kandidat tercentang: baris = [(doc_kind, nama_berkas, jenis, nomor, tahun)]."""
    src = ScrapingSource(name=f"Sumber Rekaan {baris[0][1]}", url=f"https://ojk.go.id/sumber/{baris[0][1]}",
                         source_type=JenisSumber.situs_web, default_access_classification=KlasifikasiAkses.publik,
                         default_document_role=PeranDokumen.corpus_eksisting)
    db.add(src)
    db.flush()
    sesi = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode="test", status=StatusPindai.siap_dipilih)
    db.add(sesi)
    db.flush()
    for kind, fn, jenis, nomor, tahun in baris:
        url = f"https://ojk.go.id/rekaan/{fn}"
        db.add(ScanCandidate(scan_id=sesi.id, url=url, url_hash=hashlib.sha256(url.encode()).hexdigest(), filename=fn,
                             document_title=fn.rsplit(".", 1)[0], doc_kind=kind, regulation_type=jenis,
                             regulation_number=nomor, regulation_year=tahun, size_bytes=1000,
                             match_status=StatusKandidat.baru, selected=True))
    db.commit()
    return sesi


@pytest.fixture
def crawler_rekaan(monkeypatch):
    def fetch(self, url, **kw):
        return FetchedFile(content=make_pdf(f"isi rekaan {url}"), filename=url.rsplit("/", 1)[-1],
                           final_url=url, content_type="application/pdf")
    monkeypatch.setattr("app.services.scan_service.get_crawler",
                        lambda *a, **kw: type("CrawlerRekaan", (), {"fetch": fetch})())


def _tarik(client: TestClient, sesi: ScanSession) -> None:
    r = client.post(f"/api/v1/scans/{sesi.id}/pull?wait=true",
                    json={"destination": "knowledge_base", "naming_format": ["jenis", "nomor", "tahun"]})
    assert r.status_code == 200 and r.json()["status"] == "selesai", r.text


def _ekstraksi(client: TestClient, doc_id: int) -> dict:
    """Simulasi lapisan data: ekstraksi tanpa kunci_identitas -> backend memakai kunci cadangan."""
    r = client.patch(f"/api/v1/internal/documents/{doc_id}/extraction?force=true", headers=INTERNAL,
                     json={"full_text": "Teks lengkap rekaan untuk pengujian lampiran."})
    assert r.status_code == 200, r.text
    return r.json()


def _dok(db: Session, nama_berkas: str) -> Document:
    db.expire_all()
    return db.query(Document).filter(Document.original_filename == nama_berkas).one()


def _tanpa_duplikat(db: Session) -> None:
    db.expire_all()
    assert db.query(Document).filter(Document.is_active == False).count() == 0  # noqa: E712
    assert db.query(AuditLog).filter(AuditLog.action == DUPLICATE_IDENTITY_DETECTED).count() == 0


POJK20 = ("POJK", "20 Tahun 2025", 2025)


def test_l04_tarik_utama_dulu_lalu_ekstraksi(client: TestClient, db_session: Session, crawler_rekaan):
    sesi = _sesi(db_session, [("utama", "pojk-20-2025.pdf", *POJK20), ("abstrak", "abstrak-pojk-20-2025.pdf", *POJK20),
                              ("faq", "faq-pojk-20-2025.pdf", *POJK20)])
    _tarik(client, sesi)
    for fn in ("pojk-20-2025.pdf", "abstrak-pojk-20-2025.pdf", "faq-pojk-20-2025.pdf"):
        _ekstraksi(client, _dok(db_session, fn).id)

    utama = _dok(db_session, "pojk-20-2025.pdf")
    assert utama.is_active and not utama.is_attachment and utama.identity_key == "POJK|20|2025"
    for fn, label in (("abstrak-pojk-20-2025.pdf", "Abstrak"), ("faq-pojk-20-2025.pdf", "FAQ")):
        d = _dok(db_session, fn)
        assert (d.is_active, d.is_attachment, d.attachment_label, d.identity_key, d.parent_identity_key,
                d.parent_document_id) == (True, True, label, None, "POJK|20|2025", utama.id), fn
    _tanpa_duplikat(db_session)

    detail = client.get(f"/api/v1/documents/{utama.id}").json()
    assert sorted(x["attachment_label"] for x in detail["lampiran"]) == ["Abstrak", "FAQ"]


def test_l05_urutan_dibalik_lampiran_dulu(client: TestClient, db_session: Session, crawler_rekaan):
    """Lampiran ditarik lebih dulu (induk belum ada) -> tertaut lewat link_pending_children saat induk mendapat kunci."""
    _tarik(client, _sesi(db_session, [("abstrak", "abs-pojk-20-2025.pdf", *POJK20),
                                      ("lampiran", "Lampiran II POJK 20 2025.pdf", *POJK20)]))
    lamp = _dok(db_session, "Lampiran II POJK 20 2025.pdf")
    assert lamp.is_attachment and lamp.attachment_label == "Lampiran II" and lamp.parent_document_id is None
    _ekstraksi(client, lamp.id)

    _tarik(client, _sesi(db_session, [("utama", "salinan-pojk-20-2025.pdf", *POJK20)]))
    utama = _dok(db_session, "salinan-pojk-20-2025.pdf")
    _ekstraksi(client, utama.id)
    for fn in ("abs-pojk-20-2025.pdf", "Lampiran II POJK 20 2025.pdf"):
        d = _dok(db_session, fn)
        assert d.parent_document_id == utama.id and d.identity_key is None and d.is_active, fn
    _tanpa_duplikat(db_session)


def test_l06_non_ojk_pbi_lampiran_terpecah(client: TestClient, db_session: Session, crawler_rekaan):
    pbi = ("PBI", "7/1/PBI/2005", 2005)
    _tarik(client, _sesi(db_session, [("utama", "pbi-7-1-2005.pdf", *pbi), ("lampiran", "lampiran-1-pbi-7-1-2005.pdf", *pbi),
                                      ("lampiran", "lampiran-2-pbi-7-1-2005.pdf", *pbi), ("faq", "faq-pbi-7-1-2005.pdf", *pbi)]))
    for fn in ("pbi-7-1-2005.pdf", "lampiran-1-pbi-7-1-2005.pdf", "lampiran-2-pbi-7-1-2005.pdf", "faq-pbi-7-1-2005.pdf"):
        _ekstraksi(client, _dok(db_session, fn).id)
    utama = _dok(db_session, "pbi-7-1-2005.pdf")
    assert utama.identity_key == "PBI|7/1|2005"
    anak = {fn: _dok(db_session, fn) for fn in ("lampiran-1-pbi-7-1-2005.pdf", "lampiran-2-pbi-7-1-2005.pdf", "faq-pbi-7-1-2005.pdf")}
    assert {fn: (d.attachment_label, d.parent_document_id, d.identity_key) for fn, d in anak.items()} == {
        "lampiran-1-pbi-7-1-2005.pdf": ("Lampiran 1", utama.id, None),
        "lampiran-2-pbi-7-1-2005.pdf": ("Lampiran 2", utama.id, None),
        "faq-pbi-7-1-2005.pdf": ("FAQ", utama.id, None)}
    _tanpa_duplikat(db_session)


def test_l07_non_regulasi_dan_tanpa_doc_kind_perilaku_lama(db_session: Session, test_storage):
    """non_regulasi tidak diubah perilakunya; unggah manual (doc_kind None) tetap heuristik nama berkas."""
    svc = IngestService(db_session, test_storage)

    def opsi(kind):
        return IngestOptions(access_classification=KlasifikasiAkses.publik,
                             document_role=PeranDokumen.corpus_eksisting, doc_kind=kind)

    hasil = svc.ingest_batch([IngestItem("nda-rekaan.pdf", make_pdf("nda rekaan"))], opsi("non_regulasi"))
    doc_nda = db_session.get(Document, hasil.results[0].document_id)
    assert doc_nda.is_attachment is False
    hasil = svc.ingest_batch([IngestItem("Lampiran III rekaan.pdf", make_pdf("lampiran manual"))], opsi(None))
    doc_lamp = db_session.get(Document, hasil.results[0].document_id)
    assert (doc_lamp.is_attachment, doc_lamp.attachment_label) == (True, "Lampiran III")
    hasil = svc.ingest_batch([IngestItem("abstrak-tanpa-doc-kind.pdf", make_pdf("abstrak manual"))], opsi(None))
    assert db_session.get(Document, hasil.results[0].document_id).is_attachment is False


# ---------------------------------------------------------------------------
# B. Skrip pemulihan data lama
# ---------------------------------------------------------------------------
def _doc(db: Session, judul: str, *, hash_: str, aktif: bool = False, dup_of: int = None, key: str = None,
         hal: int = 2, url: str = None, ukuran: int = 1000, nama_berkas: str = None) -> Document:
    d = Document(title=judul, original_filename=nama_berkas or f"{judul}.pdf", file_path_pdf=f"kb/rekaan/{hash_}.pdf",
                 file_hash=hash_.ljust(64, "0"), file_size_bytes=ukuran, page_count=hal, source_url=url,
                 access_classification=KlasifikasiAkses.publik, document_role=PeranDokumen.corpus_eksisting,
                 processing_status=StatusPemrosesan.terindeks, status_keberlakuan=StatusKeberlakuan.berlaku,
                 is_active=aktif, duplicate_of_id=dup_of, identity_key=key,
                 deactivated_reason=None if aktif else f"duplikat_identitas: sama dengan dokumen #{dup_of} ({key})")
    db.add(d)
    db.flush()
    return d


@pytest.fixture
def data_staging(db_session: Session):
    """Meniru staging: kelompok POJK 20/2025 (jelas), SEOJK 9/2015 (ambigu), pemenang abstrak (ambigu).

    Salinan identik (hash+ukuran sama) tidak bisa ada di tabel documents (uq_documents_hash_size); cabang
    "identik" skrip diuji terpisah di test_l10 dengan ukuran berbeda.
    """
    src = ScrapingSource(name="Sumber Rekaan Skrip", url="https://ojk.go.id/rekaan", source_type=JenisSumber.situs_web)
    db_session.add(src)
    db_session.flush()
    sesi = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode="test", status=StatusPindai.selesai)
    db_session.add(sesi)
    db_session.flush()

    def kand(fn, kind, *, document_id=None, match_document_id=None, url=None):
        url = url or f"https://ojk.go.id/rekaan/{fn}"
        db_session.add(ScanCandidate(scan_id=sesi.id, url=url, url_hash=hashlib.sha256(url.encode()).hexdigest(),
                                     filename=fn, doc_kind=kind, document_id=document_id,
                                     match_document_id=match_document_id, match_status=StatusKandidat.baru))

    k = "POJK|20|2025"
    w1 = _doc(db_session, "POJK 20 2025 utama", hash_="a1", aktif=True, key=k, hal=91)
    # Seperti staging: abstrak/FAQ/lampiran yang terlanjur nonaktif berjudul sama dengan dokumen utama (judul dari
    # metadata); nama berkas asli dipertahankan (label "Lampiran I" dibaca dari nama berkas).
    abs1 = _doc(db_session, w1.title, hash_="a2", dup_of=w1.id, key=k, nama_berkas="POJK 20 2025 abstrak.pdf")
    faq1 = _doc(db_session, w1.title, hash_="a3", dup_of=w1.id, key=k, hal=4, nama_berkas="POJK 20 2025 faq.pdf")
    lamp1 = _doc(db_session, w1.title, hash_="a4", dup_of=w1.id, key=k, hal=3,
                 url="https://ojk.go.id/rekaan/lampiran-i-pojk-20-2025.pdf", nama_berkas="Lampiran I POJK 20 2025.pdf")
    asing = _doc(db_session, "POJK 20 2025 tanpa kandidat", hash_="a5", dup_of=w1.id, key=k)
    kand("pojk-20-2025.pdf", "utama", document_id=w1.id)
    kand("abstrak-pojk-20-2025.pdf", "abstrak", document_id=abs1.id)
    kand("faq-pojk-20-2025.pdf", "faq", match_document_id=faq1.id)
    kand("lampiran-i-pojk-20-2025.pdf", "lampiran")  # dicari lewat source_url

    k2 = "SEOJK|9|2015"
    w2 = _doc(db_session, "Akuntansi Murabahah", hash_="b1", aktif=True, key=k2, hal=60)
    bab = [_doc(db_session, j, hash_=h, dup_of=w2.id, key=k2, hal=40)
           for j, h in (("Akuntansi Ijarah", "b2"), ("BAB 3", "b3"), ("SEOJK 9 2015 surat edaran", "b4"))]
    abs2 = _doc(db_session, "Abstrak SEOJK 9 2015", hash_="b5", dup_of=w2.id, key=k2)
    kand("murabahah.pdf", "utama", document_id=w2.id)
    for i, d in enumerate(bab):
        kand(f"bab-{i}.pdf", "utama", document_id=d.id)
    kand("abstrak-seojk-9-2015.pdf", "abstrak", document_id=abs2.id)

    k3 = "PBI|7/1|2005"
    w3 = _doc(db_session, "Abstrak PBI 7/1/2005", hash_="c1", aktif=True, key=k3)
    faq3 = _doc(db_session, "FAQ PBI 7/1/2005", hash_="c2", dup_of=w3.id, key=k3)
    kand("abs-pbi.pdf", "abstrak", document_id=w3.id)
    kand("faq-pbi.pdf", "faq", document_id=faq3.id)
    db_session.commit()
    return {"w1": w1.id, "abs1": abs1.id, "faq1": faq1.id, "lamp1": lamp1.id, "asing": asing.id,
            "w2": w2.id, "bab": [d.id for d in bab], "abs2": abs2.id, "w3": w3.id, "faq3": faq3.id}


def _potret(db: Session):
    db.expire_all()
    kolom = ("is_active", "is_attachment", "attachment_label", "identity_key", "parent_identity_key",
             "parent_document_id", "duplicate_of_id")
    return {d.id: tuple(getattr(d, c) for c in kolom) for d in db.query(Document).order_by(Document.id)}


def test_l08_dry_run_tidak_mengubah_dan_rencana_benar(db_session: Session, data_staging, capsys):
    sebelum = _potret(db_session)
    assert skrip.main([]) == 0
    keluaran = capsys.readouterr().out
    assert _potret(db_session) == sebelum
    assert db_session.query(AuditLog).count() == 0

    ids = data_staging
    rencana = {a.doc.id: (a.tindakan, a.doc_kind, a.asal_doc_kind)
               for k in skrip.susun_rencana(db_session) for a in k.sasaran}
    assert rencana == {
        ids["abs1"]: ("PULIHKAN", "abstrak", "document_id"),
        ids["faq1"]: ("PULIHKAN", "faq", "match_document_id"),
        ids["lamp1"]: ("PULIHKAN", "lampiran", "source_url"),
        ids["asing"]: ("MANUAL", None, None),
        **{i: ("MANUAL", "utama", "document_id") for i in ids["bab"]},
        ids["abs2"]: ("MANUAL", "abstrak", "document_id"),       # kelompok ambigu: tidak disentuh
        ids["faq3"]: ("MANUAL", "faq", "document_id"),           # pemenang bukan dokumen utama
    }
    assert "dry-run" in keluaran
    for teks in ("PULIHKAN sebagai Abstrak", "PULIHKAN sebagai FAQ", "PULIHKAN sebagai Lampiran I"):
        assert teks in keluaran
    assert f"id={ids['asing']:<7}" in keluaran and "doc_kind=? [tidak ditemukan]" in keluaran
    assert f"=== Kelompok #{ids['w2']}" in keluaran and "lebih dari satu dokumen utama dalam kelompok (4)" in keluaran
    assert ("Ringkasan: kelompok=3, sasaran=9, akan_dipulihkan=3, perlu_keputusan_manual=6, "
            "doc_kind_tidak_ditemukan=1, salinan_identik_dibiarkan=0") in keluaran


def test_l09_kelompok_membatasi_dan_terapkan(db_session: Session, data_staging, capsys):
    ids = data_staging
    sebelum = _potret(db_session)
    assert skrip.main(["--kelompok", str(ids["w2"])]) == 0
    keluaran = capsys.readouterr().out
    assert f"Kelompok #{ids['w2']}" in keluaran and f"Kelompok #{ids['w1']}" not in keluaran

    # --id-induk = alias; terapkan satu kelompok saja
    assert skrip.main(["--id-induk", str(ids["w1"]), "--terapkan"]) == 0
    capsys.readouterr()
    sesudah = _potret(db_session)
    berubah = {i for i in sesudah if sesudah[i] != sebelum[i]}
    assert berubah == {ids["abs1"], ids["faq1"], ids["lamp1"]}
    assert sesudah[ids["abs1"]] == (True, True, "Abstrak", None, "POJK|20|2025", ids["w1"], None)
    assert sesudah[ids["faq1"]] == (True, True, "FAQ", None, "POJK|20|2025", ids["w1"], None)
    assert sesudah[ids["lamp1"]] == (True, True, "Lampiran I", None, "POJK|20|2025", ids["w1"], None)
    assert sesudah[ids["asing"]][0] is False  # doc_kind tak diketahui: tetap nonaktif
    assert sesudah[ids["w1"]] == sebelum[ids["w1"]]  # pemenang tidak diubah

    jejak = db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).order_by(AuditLog.id).all()
    assert [j.target_resource for j in jejak] == [f"document:{i}" for i in (ids["abs1"], ids["faq1"], ids["lamp1"])]
    assert jejak[0].detail["alasan"] == "pemulihan lampiran yang terlanjur dinonaktifkan sebagai duplikat"
    assert jejak[0].detail["before"]["is_active"] is False and jejak[0].detail["after"]["is_attachment"] is True
    assert jejak[0].detail["before"]["identity_key"] == "POJK|20|2025" and jejak[0].detail["after"]["identity_key"] is None

    # terapkan semua: kelompok ambigu dan pemenang-abstrak tetap tidak disentuh
    assert skrip.main(["--terapkan"]) == 0
    capsys.readouterr()
    akhir = _potret(db_session)
    for i in ids["bab"] + [ids["abs2"], ids["faq3"], ids["asing"]]:
        assert akhir[i] == sebelum[i], i
    assert db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).count() == 3

    r = skrip.susun_rencana(db_session, ids["w1"])
    assert [(a.doc.id, a.tindakan) for a in r[0].sasaran] == [(ids["asing"], "MANUAL")]  # sisa kelompok #w1


def test_l10_hash_sama_beda_ukuran_dianggap_identik(db_session: Session, data_staging, capsys):
    """Cabang pengaman: hash sama dengan pemenang -> salinan identik, dibiarkan nonaktif."""
    ids = data_staging
    w1 = db_session.get(Document, ids["w1"])
    salin = _doc(db_session, "POJK 20 2025 utama (salinan)", hash_="a1", dup_of=w1.id, key=w1.identity_key, hal=91,
                 ukuran=999)
    db_session.commit()
    assert skrip.main(["--kelompok", str(ids["w1"]), "--terapkan"]) == 0
    keluaran = capsys.readouterr().out
    assert f"BIARKAN                      id={salin.id:<7}" in keluaran and "salinan_identik_dibiarkan=1" in keluaran
    db_session.expire_all()
    assert db_session.get(Document, salin.id).is_active is False


def test_l11_csv_sama_dengan_daftar_layar(db_session: Session, data_staging, tmp_path, capsys):
    import csv as _csv

    ids = data_staging
    w1 = db_session.get(Document, ids["w1"])
    _doc(db_session, "POJK 20 2025 utama (salinan) " + "x" * 90, hash_="a1", dup_of=w1.id, key=w1.identity_key,
         ukuran=999)
    db_session.commit()
    berkas = tmp_path / "rencana.csv"
    sebelum = _potret(db_session)
    assert skrip.main(["--kelompok", str(ids["w1"]), "--csv", str(berkas)]) == 0
    assert "CSV: 6 baris ditulis" in capsys.readouterr().out
    assert _potret(db_session) == sebelum  # dry-run + CSV tetap tidak mengubah data

    with open(berkas, encoding="utf-8-sig", newline="") as f:
        baris = list(_csv.DictReader(f))
    assert list(baris[0]) == list(skrip.KOLOM_CSV)
    assert [(b["peran"], b["rencana"]) for b in baris] == [
        ("pemenang", ""), ("sasaran", "PULIHKAN sebagai Abstrak"), ("sasaran", "PULIHKAN sebagai FAQ"),
        ("sasaran", "PULIHKAN sebagai Lampiran I"), ("sasaran", "MANUAL"), ("sasaran", "BIARKAN")]
    assert {b["kelompok"] for b in baris} == {str(ids["w1"])} and baris[0]["kunci_identitas"] == "POJK|20|2025"
    assert baris[1]["hash"] == "a2000000" and baris[1]["doc_kind"] == "abstrak" and baris[1]["halaman"] == "2"
    assert len(baris[5]["judul"]) == 80 and baris[5]["keterangan"] == "salinan identik pemenang (hash sama)"


# ---------------------------------------------------------------------------
# C. Pengaman kemiripan judul (v2)
# ---------------------------------------------------------------------------
JUDUL_W = "POJK 20 Tahun 2025 tentang Penyelenggaraan Layanan Rekaan"
JUDUL_LAIN = "Abstrak SEOJK 5 2019 tentang Hal Lain Rekaan"


def test_l13_kemiripan_judul():
    assert skrip.kemiripan_judul(JUDUL_W, JUDUL_W) == 1.0
    assert skrip.kemiripan_judul(JUDUL_W, "POJK 20 Tahun 2025 tentang") == 1.0  # terpotong, awalan sama >= 15 huruf
    assert skrip.kemiripan_judul("POJK 20/2025: Tentang Layanan, Rekaan!", "pojk 20 2025 tentang layanan rekaan") == 1.0
    assert skrip.kemiripan_judul(JUDUL_W, JUDUL_LAIN) < skrip.AMBANG_JUDUL == 0.85
    for a, b in (("", JUDUL_W), (None, JUDUL_W), (JUDUL_W, None), (None, None), ("", "")):
        assert skrip.kemiripan_judul(a, b) == 0.0, (a, b)


@pytest.fixture
def data_judul(db_session: Session):
    """Kelompok jelas (pemenang utama) dengan dua abstrak nonaktif: satu berjudul sama, satu berjudul regulasi lain."""
    src = ScrapingSource(name="Sumber Rekaan Judul", url="https://ojk.go.id/rekaan-judul", source_type=JenisSumber.situs_web)
    db_session.add(src)
    db_session.flush()
    sesi = ScanSession(source_id=src.id, start_url=src.url, crawl_depth=1, mode="test", status=StatusPindai.selesai)
    db_session.add(sesi)
    db_session.flush()
    k = "POJK|20|2025"
    w = _doc(db_session, JUDUL_W, hash_="d1", aktif=True, key=k, hal=50)
    sama = _doc(db_session, JUDUL_W, hash_="d2", dup_of=w.id, key=k, nama_berkas="abstrak-pojk-20-2025.pdf")
    lain = _doc(db_session, JUDUL_LAIN, hash_="d3", dup_of=w.id, key=k)
    for fn, kind, d in (("pojk-20-2025-judul.pdf", "utama", w), ("abstrak-pojk-20-2025-judul.pdf", "abstrak", sama),
                        ("abstrak-seojk-5-2019-judul.pdf", "abstrak", lain)):
        url = f"https://ojk.go.id/rekaan-judul/{fn}"
        db_session.add(ScanCandidate(scan_id=sesi.id, url=url, url_hash=hashlib.sha256(url.encode()).hexdigest(),
                                     filename=fn, doc_kind=kind, document_id=d.id, match_status=StatusKandidat.baru))
    db_session.commit()
    return {"w": w.id, "sama": sama.id, "lain": lain.id}


def test_l14_judul_berbeda_jadi_manual(db_session: Session, data_judul):
    ids = data_judul
    r = skrip.susun_rencana(db_session, ids["w"])
    assert len(r) == 1 and r[0].ambigu is None
    hasil = {a.doc.id: a for a in r[0].sasaran}
    assert (hasil[ids["sama"]].tindakan, hasil[ids["sama"]].alasan) == ("PULIHKAN", f"lampiran dari #{ids['w']}")
    assert hasil[ids["lain"]].tindakan == "MANUAL"
    assert hasil[ids["lain"]].alasan.startswith("judul berbeda dari pemenang (kemiripan ")
    assert hasil[ids["lain"]].alasan.endswith("); periksa metadata nomor/jenis")


def test_l15_terapkan_hanya_judul_mirip(db_session: Session, data_judul, capsys):
    ids = data_judul
    sebelum = _potret(db_session)
    assert skrip.main(["--kelompok", str(ids["w"]), "--terapkan"]) == 0
    assert "dipulihkan=1, perlu_keputusan_manual=1" in capsys.readouterr().out
    sesudah = _potret(db_session)
    assert sesudah[ids["sama"]] == (True, True, "Abstrak", None, "POJK|20|2025", ids["w"], None)
    assert sesudah[ids["lain"]] == sebelum[ids["lain"]] and sesudah[ids["lain"]][0] is False
    assert sesudah[ids["w"]] == sebelum[ids["w"]]
    jejak = db_session.query(AuditLog).filter(AuditLog.action == ACTIVATE_DOCUMENT).all()
    assert [j.target_resource for j in jejak] == [f"document:{ids['sama']}"]
    assert db_session.query(AuditLog).filter(AuditLog.target_resource == f"document:{ids['lain']}").count() == 0


def test_l16_csv_memuat_keterangan_manual_judul(db_session: Session, data_judul, tmp_path, capsys):
    import csv as _csv

    ids = data_judul
    berkas = tmp_path / "rencana-judul.csv"
    assert skrip.main(["--kelompok", str(ids["w"]), "--csv", str(berkas)]) == 0
    keluaran = capsys.readouterr().out
    with open(berkas, encoding="utf-8-sig", newline="") as f:
        baris = {b["id"]: b for b in _csv.DictReader(f)}
    b = baris[str(ids["lain"])]
    assert b["rencana"] == "MANUAL" and b["keterangan"].startswith("judul berbeda dari pemenang (kemiripan ")
    assert f"  ({b['keterangan']})" in keluaran  # teks sama persis dengan daftar di layar
    assert baris[str(ids["sama"])]["rencana"] == "PULIHKAN sebagai Abstrak"


# Modul app.* yang SUDAH ADA di main 791b76b (sebelum PR ini) — skrip harus bisa disalin ke container lama.
IMPOR_DIIZINKAN = {
    "app": {"database"},
    "app.crawlers.url_utils": {"normalize_url"},
    "app.models.document": {"Document"},
    "app.models.enums": {"PeranDokumen"},
    "app.models.scan_candidate": {"ScanCandidate"},
    "app.services.attachment_service": {"detect_attachment_heuristic"},
    "app.services.audit_service": {"ACTIVATE_DOCUMENT", "record_audit"},
}


def test_l12_impor_skrip_hanya_modul_lama():
    import ast

    pohon = ast.parse(Path(skrip.__file__).read_text(encoding="utf-8"))
    dipakai = {}
    for node in ast.walk(pohon):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "app":
            dipakai.setdefault(node.module, set()).update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            assert not any(a.name.split(".")[0] == "app" for a in node.names), "pakai 'from app... import ...'"
    for modul, nama in dipakai.items():
        assert modul in IMPOR_DIIZINKAN, f"modul baru/terlarang di skrip: {modul}"
        assert nama <= IMPOR_DIIZINKAN[modul], f"nama baru dari {modul}: {nama - IMPOR_DIIZINKAN[modul]}"
