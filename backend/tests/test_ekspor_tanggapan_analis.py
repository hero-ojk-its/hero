"""
tests/test_ekspor_tanggapan_analis.py
Ekspor draft tanggapan PoV (POST /api/v1/ml/tanggapan/{document_id}/ekspor) memuat tanggapan yang ditulis
analis (`sudah`, dari body atau versi tersimpan): teks analis MENGGANTIKAN usulan sistem pasal itu, pasal
kosong tetap memakai usulan sistem, pasal berdampak non-wajib yang diisi ditambahkan setelah pasal wajib.

Semua data REKAAN; layanan ML diganti httpx.MockTransport (pola tests/test_ekspor_tanggapan_pov.py).
Set env CONTOH_EKSPOR_TANGGAPAN_ANALIS=<path.docx> untuk menyimpan DOCX contoh dari test_t12.
"""
from datetime import date
import io
import json
import os
import uuid
from typing import Any

import docx
import httpx
import pypdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.main import app
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.routers.ml_gateway import get_ml_client
from app.services.audit_service import EXPORT_TANGGAPAN_POV
from app.services.tanggapan_pov_export_service import kunci_pasal, peta_tanggapan_analis, tanggapan_analis_terisi

PROFIL = "it"
JUDUL_DRAFT = "RANCANGAN POJK REKAAN TENTANG LAYANAN DIGITAL"

ISI_POKOK = "Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 3 pasal yang perlu mendapat tanggapan, yaitu:"
NARASI_2 = "Pasal 2 mengatur kewajiban penyelenggara menyusun rencana strategis teknologi informasi rekaan."
USULAN_2 = "Kami mengusulkan rencana strategis ditinjau setiap tahun (usulan sistem rekaan dua)."
NARASI_5 = "Pasal 5 mengatur bahwa penyelenggara wajib menyediakan pusat data cadangan rekaan."
USULAN_5 = "Kami mengusulkan batas waktu penyediaan pusat data cadangan 18 bulan (usulan sistem rekaan lima)."
NARASI_9 = "Pasal 9 mengatur pelaporan insiden siber paling lambat 1 hari kerja rekaan."
USULAN_9 = "Kami mengusulkan format pelaporan insiden diseragamkan (usulan sistem rekaan sembilan)."
NARASI_11 = "Pasal 11 menyebut uji ketahanan berkala atas sistem elektronik rekaan."
USULAN_11 = "Kami mengusulkan uji ketahanan mengacu standar yang berlaku (usulan sistem rekaan sebelas)."

TEKS_A = "Tanggapan analis rekaan Alfa: rencana strategis cukup ditinjau dua tahunan."
TEKS_B = "Tanggapan analis rekaan Bravo: tenggat 18 bulan terlalu singkat bagi BPR."


@pytest.fixture(autouse=True)
def pengaturan_ml(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


def _draft(db: Session) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title=JUDUL_DRAFT,
        regulation_number=f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_ekspor_tanalis_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.draft_kajian,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
        full_text=f"Isi teks rekaan {JUDUL_DRAFT}",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _pasal(nomor: int, narasi: str, usulan: str, wajib: bool) -> dict[str, Any]:
    return {"pasal": f"Pasal {nomor}", "halaman": nomor, "narasi": narasi, "usulan": usulan,
            "harmonisasi": None, "wajib": wajib, "status": "belum" if wajib else "tidak_wajib", "skor": 3}


def _laporan(draft_id: int) -> dict[str, Any]:
    """Laporan rekaan berbentuk keluaran susun_tanggapan: 3 pasal wajib di surat + 1 pasal berdampak non-wajib."""
    wajib = [(2, NARASI_2, USULAN_2), (5, NARASI_5, USULAN_5), (9, NARASI_9, USULAN_9)]
    pasal_surat = [{"pasal": f"Pasal {n}", "halaman": n, "narasi": nar, "usulan": us, "temuan": None, "dasar": []}
                   for n, nar, us in wajib]
    # urutan laporan: Pasal 2, 5, 9, 11 (non-wajib setelah pasal 9)
    berdampak = [_pasal(n, nar, us, True) for n, nar, us in wajib] + [_pasal(11, NARASI_11, USULAN_11, False)]
    return {
        "versi": "0.1-rekaan",
        "profil": {"id": PROFIL, "nama": "Unit Bisnis IT"},
        "draft": {"judul": JUDUL_DRAFT, "perihal": "Layanan Digital", "pasal": 14, "document_id": draft_id},
        "surat": {
            "kepada": "Kepala Departemen Rekaan",
            "dari": "Analis Eksekutif Rekaan",
            "hal": f"Tanggapan atas {JUDUL_DRAFT}",
            "tanggal": "(diisi manual)",
            "pembuka": "Sehubungan dengan permintaan tanggapan atas draft rekaan, bersama ini kami sampaikan tanggapan berikut:",
            "butir": [
                {"nomor": 1, "judul": "Latar Belakang", "isi": "Draft rekaan terdiri atas 14 pasal yang terbaca."},
                {"nomor": 2, "judul": "Pokok Tanggapan", "isi": ISI_POKOK, "pasal": pasal_surat},
            ],
            "penutup": "Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.",
        },
        "pasal_berdampak": berdampak,
        "kelengkapan": {"wajib": 3, "sudah": 0, "belum": 3},
        "ringkasan": {"pasal_draft": 14, "pasal_berdampak": 4},
    }


def _pasang_ml(draft_id: int, tercatat: list[httpx.Request]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        tercatat.append(request)
        return httpx.Response(200, json=_laporan(draft_id))
    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _url(document_id: int, query: str = "") -> str:
    return f"/api/v1/ml/tanggapan/{document_id}/ekspor{query}"


def _rata(teks: str) -> str:
    return " ".join(teks.split())


def _teks_docx(content: bytes) -> str:
    d = docx.Document(io.BytesIO(content))
    baris = [p.text for p in d.paragraphs]
    for tbl in d.tables:
        for row in tbl.rows:
            for cell in row.cells:
                baris.append(cell.text)
    return _rata("\n".join(baris))


def _teks_pdf(content: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(content))
    return _rata(" ".join((page.extract_text() or "") for page in reader.pages))


def _ekspor(client: TestClient, draft_id: int, fmt: str = "docx", query: str = f"?profil={PROFIL}", **body) -> str:
    resp = client.post(_url(draft_id, query), json={"format": fmt, **body})
    assert resp.status_code == 200, resp.text
    return _teks_docx(resp.content) if fmt == "docx" else _teks_pdf(resp.content)


def _audit_ekspor(db: Session, document_id: int) -> list[AuditLog]:
    db.expire_all()
    return (
        db.query(AuditLog)
        .filter(AuditLog.action == EXPORT_TANGGAPAN_POV, AuditLog.target_resource == f"document:{document_id}")
        .order_by(AuditLog.id)
        .all()
    )


# ---------------------------------------------------------------------------
# Fungsi kecil: kunci & aturan terisi
# ---------------------------------------------------------------------------

def test_t01_kunci_dan_aturan_terisi():
    for nilai in ("Pasal 5", "pasal  5", "5", " PASAL 5 ", "Pasal\t5", "pasal 5"):
        assert kunci_pasal(nilai) == "5", nilai
    assert kunci_pasal("Pasal 5A") == "5A"
    assert kunci_pasal("pasal 5a") == "5A"
    assert kunci_pasal("Pasal 5") != kunci_pasal("Pasal 50")

    for teks in ("", "   ", "...!!", "ok", "a b c", "-- ? --", None, 7):
        assert tanggapan_analis_terisi(teks) is False, teks
    for teks in ("Setuju", "ok ya ini", "  abc  "):
        assert tanggapan_analis_terisi(teks) is True, teks

    assert peta_tanggapan_analis({"Pasal 5": "  Teks rekaan  ", "Pasal 9": "ok", "pasal 2": "baris\nkedua"}) == {
        "5": "Teks rekaan",
        "2": "baris kedua",
    }
    assert peta_tanggapan_analis(None) == {}


# ---------------------------------------------------------------------------
# DOCX & PDF memuat teks analis
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_t02_teks_analis_menggantikan_usulan_sistem(client: TestClient, db_session: Session, fmt: str):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(draft.id, tercatat)

    sudah = {"Pasal 2": TEKS_A, "Pasal 5": TEKS_B}
    teks = _ekspor(client, draft.id, fmt, sudah=sudah)

    assert f"a. {NARASI_2} {TEKS_A}" in teks
    assert f"b. {NARASI_5} {TEKS_B}" in teks
    assert USULAN_2 not in teks
    assert USULAN_5 not in teks
    # pasal wajib ketiga tidak diisi: tetap usulan sistem
    assert f"c. {NARASI_9} {USULAN_9}" in teks
    # kalimat pembuka butir Pokok Tanggapan dari pipeline tidak diubah; pasal non-wajib yang tidak diisi tidak masuk
    assert ISI_POKOK in teks
    assert NARASI_11 not in teks and "d. Pasal" not in teks
    # `sudah` yang sama diteruskan ke layanan analisa
    assert json.loads(tercatat[0].content) == sudah


@pytest.mark.parametrize("kunci", ["pasal 2", "Pasal  2", "2", " PASAL 2 "])
def test_t03_normalisasi_kunci(client: TestClient, db_session: Session, kunci: str):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks = _ekspor(client, draft.id, sudah={kunci: TEKS_A})
    assert f"a. {NARASI_2} {TEKS_A}" in teks
    assert USULAN_2 not in teks
    assert USULAN_5 in teks and USULAN_9 in teks


@pytest.mark.parametrize("isi", ["", "   ", "...!!", "ok", "a b", "-?-"], ids=["kosong", "spasi", "tanda_baca", "ok", "pendek", "simbol"])
def test_t04_teks_kosong_tetap_usulan_sistem(client: TestClient, db_session: Session, isi: str):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks = _ekspor(client, draft.id, sudah={"Pasal 2": isi, "Pasal 11": isi})
    assert f"a. {NARASI_2} {USULAN_2}" in teks
    assert f"b. {NARASI_5} {USULAN_5}" in teks
    assert f"c. {NARASI_9} {USULAN_9}" in teks
    assert NARASI_11 not in teks


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_t05_pasal_non_wajib_diisi_ditambahkan_setelah_wajib(client: TestClient, db_session: Session, fmt: str):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks_11 = "Tanggapan analis rekaan Charlie untuk pasal non-wajib."
    teks = _ekspor(client, draft.id, fmt, sudah={"pasal 11": teks_11, "Pasal 5": TEKS_B})

    assert f"d. {NARASI_11} {teks_11}" in teks
    assert USULAN_11 not in teks
    assert teks.index(USULAN_9) < teks.index(f"d. {NARASI_11}")
    assert f"b. {NARASI_5} {TEKS_B}" in teks
    assert ISI_POKOK in teks  # kalimat pembuka (jumlah pasal dari pipeline) tidak diubah


def test_t06_kunci_tak_dikenal_diabaikan(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks_asing = "Teks rekaan untuk pasal yang tidak ada di laporan Zulu."
    resp = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"sudah": {"Pasal 99": teks_asing, "Pasal 2": TEKS_A}})
    assert resp.status_code == 200, resp.text
    teks = _teks_docx(resp.content)
    assert teks_asing not in teks and "Zulu" not in teks
    assert "Pasal 99" not in teks
    assert f"a. {NARASI_2} {TEKS_A}" in teks
    assert "d. Pasal" not in teks


# ---------------------------------------------------------------------------
# Ekspor dari versi tersimpan
# ---------------------------------------------------------------------------

def test_t07_ekspor_versi_memuat_teks_versi_itu(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(draft.id, tercatat)

    url_versi = f"/api/v1/ml/tanggapan/{draft.id}/versi"
    v1 = {"Pasal 2": "TEKS V1 tanggapan analis rekaan."}
    v2 = {"Pasal 2": "TEKS V2 tanggapan analis rekaan.", "Pasal 9": "TEKS V2 tambahan pasal sembilan."}
    assert client.post(url_versi, json={"profil": PROFIL, "sudah": v1}).status_code == 201
    assert client.post(url_versi, json={"profil": PROFIL, "sudah": v2}).status_code == 201

    berkas = {}
    for nomor in (1, 2):
        resp = client.post(_url(draft.id, f"?profil={PROFIL}&versi={nomor}"), json={"format": "docx"})
        assert resp.status_code == 200, resp.text
        berkas[nomor] = resp.content

    teks_1, teks_2 = _teks_docx(berkas[1]), _teks_docx(berkas[2])
    assert "TEKS V1" in teks_1 and "TEKS V2" not in teks_1
    assert USULAN_2 not in teks_1 and USULAN_9 in teks_1
    assert "TEKS V2" in teks_2 and "TEKS V1" not in teks_2
    assert USULAN_2 not in teks_2 and USULAN_9 not in teks_2
    assert berkas[1] != berkas[2]
    assert [json.loads(r.content) for r in tercatat] == [v1, v2]


# ---------------------------------------------------------------------------
# Keamanan teks & audit
# ---------------------------------------------------------------------------

def test_t08_karakter_html_aman_di_pdf(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks_html = "Tanggapan <b>tebal</b> & <script>alert(1)</script> rekaan <para>"
    resp = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"format": "pdf", "sudah": {"Pasal 2": teks_html}})
    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"%PDF-")
    teks = _teks_pdf(resp.content)
    # tag tampil apa adanya (di-escape), bukan ditafsirkan sebagai markup
    assert f"a. {NARASI_2} {teks_html}" in teks

    resp = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"format": "docx", "sudah": {"Pasal 2": teks_html}})
    assert resp.status_code == 200
    assert teks_html in _teks_docx(resp.content)


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_t09_baris_baru_dan_karakter_kontrol(client: TestClient, db_session: Session, fmt: str):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    teks = _ekspor(client, draft.id, fmt, sudah={"Pasal 2": "  Baris pertama rekaan.\nBaris kedua\x07 rekaan.\r\nBaris ketiga.  "})
    assert f"a. {NARASI_2} Baris pertama rekaan. Baris kedua rekaan. Baris ketiga." in teks


def test_t10_audit_tanpa_teks_analis(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    sudah = {"Pasal 2": TEKS_A, "Pasal 11": "Teks rahasia rekaan Echo non-wajib.", "Pasal 99": "Teks rahasia rekaan Foxtrot."}
    resp = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"format": "pdf", "sudah": sudah})
    assert resp.status_code == 200

    entri = _audit_ekspor(db_session, draft.id)
    assert len(entri) == 1
    detail = entri[0].detail
    assert detail["document_id"] == draft.id
    assert detail["profil"] == PROFIL
    assert detail["format"] == "pdf"
    assert detail["harmonisasi_disaring"] is False
    assert detail["jumlah_pasal"] == 3
    isi = json.dumps(detail, ensure_ascii=False)
    for rahasia in (TEKS_A, "Alfa", "Echo", "Foxtrot", "Pasal 99"):
        assert rahasia not in isi


def test_t11_tanpa_sudah_perilaku_lama(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    for body in ({}, {"sudah": {}}, {"sudah": None}):
        teks = _ekspor(client, draft.id, **body)
        assert f"a. {NARASI_2} {USULAN_2}" in teks
        assert f"b. {NARASI_5} {USULAN_5}" in teks
        assert f"c. {NARASI_9} {USULAN_9}" in teks
        assert NARASI_11 not in teks


def test_t12_contoh_docx(client: TestClient, db_session: Session):
    """DOCX contoh (data rekaan) untuk dibuka manual; disimpan hanya bila env CONTOH_EKSPOR_TANGGAPAN_ANALIS diset."""
    draft = _draft(db_session)
    _pasang_ml(draft.id, [])

    sudah = {"Pasal 2": TEKS_A, "pasal 5": TEKS_B, "Pasal 11": "Tanggapan analis rekaan Charlie untuk pasal non-wajib."}
    resp = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"format": "docx", "sudah": sudah})
    assert resp.status_code == 200
    teks = _teks_docx(resp.content)
    assert TEKS_A in teks and TEKS_B in teks and "Charlie" in teks

    tujuan = os.environ.get("CONTOH_EKSPOR_TANGGAPAN_ANALIS")
    if tujuan:
        with open(tujuan, "wb") as f:
            f.write(resp.content)
        sebelum = client.post(_url(draft.id, f"?profil={PROFIL}"), json={"format": "docx"})
        with open(os.path.splitext(tujuan)[0] + "_tanpa_tanggapan.docx", "wb") as f:
            f.write(sebelum.content)
