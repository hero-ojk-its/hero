"""
tests/test_ekspor_tanggapan_pov.py
Pengujian ekspor draft tanggapan PoV ke DOCX/PDF (#82, US-58):
- POST /api/v1/ml/tanggapan/{document_id}/ekspor

Semua data REKAAN; layanan ML diganti httpx.MockTransport (pola tests/test_gateway_tanggapan_pov.py).
"""
from datetime import date, datetime, timedelta, timezone
import io
import json
import uuid
from typing import Any, Optional

import docx
import httpx
import jwt
import pypdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.core.permissions import PeranPengguna
from app.main import app
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.models.user import User
from app.routers.auth import ALGORITHM
from app.routers.ml_gateway import CATATAN_AKSES_TANGGAPAN, get_ml_client
from app.services.audit_service import EXPORT_TANGGAPAN_POV

MEDIA_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
JUDUL_DRAFT = "RANCANGAN POJK REKAAN TENTANG KETAHANAN SIBER"
JUDUL_DRAFT_RAPI = "Rancangan POJK Rekaan tentang Ketahanan Siber"
JUDUL_RAHASIA = "Peraturan Rekaan Omega Kerahasiaan Sandi Internal"
NOMOR_RAHASIA = "88/SEOJK.98/2026"

PEMBUKA = "Sehubungan dengan permintaan tanggapan atas draft rekaan, bersama ini kami sampaikan tanggapan berikut:"
ISI_LATAR = "Draft mengatur ketahanan siber rekaan dan terdiri atas 12 pasal yang terbaca."
ISI_POKOK = "Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 2 pasal yang perlu mendapat tanggapan, yaitu:"
ISI_HAL_LAIN = "Draft merujuk peraturan rekaan yang telah dicabut."
NARASI_5 = "Pasal 5 mengatur bahwa penyelenggara wajib menyediakan sistem elektronik yang andal."
USULAN_5 = "Kami mengusulkan batas waktu penyesuaian 12 bulan."
NARASI_9 = "Ketentuan peralihan memberi waktu enam bulan bagi penyelenggara."
USULAN_9 = "Kami mengusulkan agar masa penyesuaian memperhitungkan waktu pengujian sistem."
PENUTUP = "Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih."


@pytest.fixture(autouse=True)
def pengaturan_ml(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ml_service_url", "http://ml-test:8100")
    monkeypatch.setattr(settings, "protect_non_public_when_auth_disabled", True)
    monkeypatch.setattr(settings, "auth_enabled", False)
    yield
    app.dependency_overrides.pop(get_ml_client, None)


def _dok(
    db: Session,
    judul: str,
    *,
    peran: PeranDokumen = PeranDokumen.corpus_eksisting,
    akses: KlasifikasiAkses = KlasifikasiAkses.publik,
    nomor: Optional[str] = None,
) -> Document:
    rnd = uuid.uuid4().hex[:10]
    doc = Document(
        title=judul,
        regulation_number=nomor or f"{rnd}/POJK.01/2026",
        regulation_type="POJK",
        release_date=date(2026, 1, 1),
        regulation_year=2026,
        file_path_pdf=f"kb/POJK/2026/{rnd}.pdf",
        file_hash=f"hash_ekspor_tpov_{rnd}",
        file_size_bytes=100,
        standardized_filename=f"{rnd}.pdf",
        access_classification=akses,
        document_role=peran,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        is_active=True,
        full_text=f"Isi teks rekaan {judul}",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _draft(db: Session) -> Document:
    return _dok(db, JUDUL_DRAFT, peran=PeranDokumen.draft_kajian)


def _laporan(
    draft_id: int,
    pembanding: Optional[dict[str, Any]] = None,
    *,
    dengan_pasal: bool = True,
    dengan_hal_lain: bool = True,
) -> dict[str, Any]:
    """Laporan tanggapan rekaan berbentuk keluaran susun_tanggapan (pipeline/hero/tanggapan/pov.py, `_surat`)."""
    narasi_5, usulan_5, temuan_5, harm = NARASI_5, USULAN_5, None, None
    if pembanding is not None:
        nama_pb = f"Pasal 7 {pembanding.get('nomor', '')} tentang {pembanding.get('judul', '')}"
        harm = {
            "jenis": "konflik",
            "istilah": "Kontradiktif",
            "alasan": f"Rumusan bertentangan dengan {nama_pb}.",
            "perbedaan": [],
            "pembanding": {
                "document_id": pembanding.get("document_id"),
                "judul": pembanding.get("judul"),
                "key": f"SEOJK|{pembanding.get('nomor', '')}|2026",
                "pasal": "7",
                "halaman": 3,
            },
        }
        narasi_5 = f"{NARASI_5} Ketentuan tersebut berbeda dengan {nama_pb} yang masih berlaku."
        usulan_5 = f"{USULAN_5} Kami juga mengusulkan agar ketentuan ini diselaraskan dengan {nama_pb}."
        temuan_5 = "Kontradiktif"

    pasal_surat = [
        {"pasal": "Pasal 5", "halaman": 2, "narasi": narasi_5, "usulan": usulan_5, "temuan": temuan_5, "dasar": []},
        {"pasal": "Pasal 9", "halaman": 4, "narasi": NARASI_9, "usulan": USULAN_9, "temuan": None, "dasar": []},
    ] if dengan_pasal else []
    pasal_berdampak = [
        {"pasal": "Pasal 5", "halaman": 2, "narasi": narasi_5, "usulan": usulan_5, "harmonisasi": harm, "wajib": True},
        {"pasal": "Pasal 9", "halaman": 4, "narasi": NARASI_9, "usulan": USULAN_9, "harmonisasi": None, "wajib": True},
    ] if dengan_pasal else []
    butir = [
        {"nomor": 1, "judul": "Latar Belakang", "isi": ISI_LATAR},
        {"nomor": 2, "judul": "Pokok Tanggapan", "isi": ISI_POKOK, "pasal": pasal_surat},
    ]
    if dengan_hal_lain:
        butir.append({"nomor": 3, "judul": "Hal Lain", "isi": ISI_HAL_LAIN})
    return {
        "versi": "0.1-rekaan",
        "profil": {"id": "it", "nama": "Unit Bisnis IT"},
        "draft": {"judul": JUDUL_DRAFT, "perihal": "Rekaan", "pasal": 12, "document_id": draft_id},
        "surat": {
            "kepada": "Kepala Departemen Rekaan",
            "dari": "Analis Eksekutif Rekaan",
            "hal": f"Tanggapan atas {JUDUL_DRAFT}",
            "tanggal": "(diisi manual)",
            "pembuka": PEMBUKA,
            "butir": butir,
            "penutup": PENUTUP,
        },
        "pasal_berdampak": pasal_berdampak,
        "kelengkapan": {"wajib": 2, "sudah": 0, "belum": 2},
        "ringkasan": {"pasal_draft": 12, "pasal_berdampak": len(pasal_berdampak)},
        "catatan": "Draft — wajib ditelaah analis.",
    }


def _pasang_ml(handler) -> None:
    app.dependency_overrides[get_ml_client] = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _ml_tanggapan(draft_id: int, pembanding: Optional[dict[str, Any]], tercatat: list[httpx.Request], **kw):
    def handler(request: httpx.Request) -> httpx.Response:
        tercatat.append(request)
        dengan = request.url.params.get("dengan_harmonisasi") == "true"
        return httpx.Response(200, json=_laporan(draft_id, pembanding if dengan else None, **kw))
    return handler


def _teks_docx(content: bytes) -> str:
    d = docx.Document(io.BytesIO(content))
    baris = [p.text for p in d.paragraphs]
    for tbl in d.tables:
        for row in tbl.rows:
            for cell in row.cells:
                baris.append(cell.text)
    return "\n".join(baris)


def _teks_pdf(content: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(content))
    return " ".join(" ".join((page.extract_text() or "").split()) for page in reader.pages)


def _rata(teks: str) -> str:
    return " ".join(teks.split())


def _audit_ekspor(db: Session, document_id: int) -> list[AuditLog]:
    db.expire_all()
    return (
        db.query(AuditLog)
        .filter(AuditLog.action == EXPORT_TANGGAPAN_POV, AuditLog.target_resource == f"document:{document_id}")
        .all()
    )


def _token(user: User) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user.username, "exp": now + timedelta(hours=2), "iat": now},
                      settings.secret_key, algorithm=ALGORITHM)


def _pengguna(db: Session, peran: PeranPengguna) -> User:
    u = User(username=f"etpov_{uuid.uuid4().hex[:8]}", hashed_password="$2b$12$dummyhasheksportanggapanpov",
             role=peran, is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _url(document_id: int, query: str = "") -> str:
    return f"/api/v1/ml/tanggapan/{document_id}/ekspor{query}"


def _isi_wajib(teks: str, isi_pasal_5: str = USULAN_5) -> None:
    """Isi surat yang wajib ada di DOCX maupun PDF (teks sudah dirapatkan spasinya).
    `isi_pasal_5`: usulan sistem, atau teks analis bila analis mengisi Pasal 5 (menggantikan usulan sistem)."""
    for potongan in (
        f"Tanggapan atas {JUDUL_DRAFT_RAPI}",
        PEMBUKA,
        "Latar Belakang", ISI_LATAR,
        "Pokok Tanggapan", ISI_POKOK,
        "Hal Lain", ISI_HAL_LAIN,
        f"a. {NARASI_5}", isi_pasal_5,
        f"b. Pasal 9: {NARASI_9}", USULAN_9,
        PENUTUP,
        "Kepala Departemen Rekaan", "Analis Eksekutif Rekaan",
        "CATATAN DINAS",
    ):
        assert _rata(potongan) in teks, potongan
    assert f"Tanggapan atas {JUDUL_DRAFT}" not in teks


# ---------------------------------------------------------------------------
# DOCX / PDF
# ---------------------------------------------------------------------------

def test_e01_docx_memuat_surat_lengkap(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, None, tercatat))

    sudah = {"Pasal 5": "Tanggapan analis rekaan."}
    resp = client.post(_url(draft.id, "?profil=it"), json={"sudah": sudah})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == MEDIA_DOCX
    assert resp.headers["x-tanggapan-harmonisasi-disaring"] == "false"
    disp = resp.headers["content-disposition"]
    assert disp.startswith('attachment; filename="Draft_Tanggapan_it_RANCANGAN_POJK_REKAAN_TENTANG_KETAHANAN_SIBER.docx"')
    assert "filename*=UTF-8''Draft_Tanggapan_it_" in disp

    teks = _rata(_teks_docx(resp.content))
    # Pasal 5 diisi analis: teks analis menggantikan usulan sistem Pasal 5
    _isi_wajib(teks, isi_pasal_5=sudah["Pasal 5"])
    assert USULAN_5 not in teks
    assert "(temuan harmonisasi:" not in teks

    d = docx.Document(io.BytesIO(resp.content))
    assert len(d.tables) == 1  # hanya blok identitas; tanpa tabel temuan kosong
    assert not any(p.text.startswith("i. ") for p in d.paragraphs)

    assert len(tercatat) == 1
    req = tercatat[0]
    assert req.method == "POST"
    assert req.url.path == f"/tanggapan/{draft.id}"
    assert req.url.params.get("profil") == "it"
    assert req.url.params.get("dengan_harmonisasi") == "true"
    assert json.loads(req.content) == sudah


def test_e02_pdf_memuat_surat_lengkap(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    pb = _dok(db_session, "POJK Rekaan Pembanding Publik E02")
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, {"document_id": pb.id, "judul": pb.title, "nomor": pb.regulation_number}, tercatat))

    resp = client.post(_url(draft.id), json={"format": "pdf"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content.startswith(b"%PDF-")
    assert resp.headers["x-tanggapan-harmonisasi-disaring"] == "false"
    # profil kosong: nama berkas memakai id profil dari laporan
    assert 'filename="Draft_Tanggapan_it_RANCANGAN_POJK_REKAAN_TENTANG_KETAHANAN_SIBER.pdf"' in resp.headers["content-disposition"]

    teks = _teks_pdf(resp.content)
    _isi_wajib(teks)
    assert "(temuan harmonisasi: Kontradiktif)" in teks
    assert pb.title in teks  # pembanding publik boleh tampil
    assert len(tercatat) == 1


def test_e03_isian_form_dipakai_apa_adanya(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, None, tercatat))

    isian = {
        "nomor_cd": "CD-07/DPEA/2026",
        "hal": "TANGGAPAN KHUSUS ATAS RPOJK REKAAN",
        "yth": "Direktur Rekaan",
        "dari": "Kepala Bagian Rekaan",
        "sifat": "Segera",
        "lampiran": "1 (satu) berkas",
        "tanggal": "2026-11-13",
        "penandatangan_jabatan": "Kepala Bagian Kajian Rekaan",
        "penandatangan_nama": "Nama Penandatangan Rekaan",
        "penandatangan_nip": "198001012005011001",
    }
    for fmt, ambil in (("docx", _teks_docx), ("pdf", _teks_pdf)):
        resp = client.post(_url(draft.id), json={**isian, "format": fmt})
        assert resp.status_code == 200, resp.text
        teks = _rata(ambil(resp.content))
        assert "NOMOR CD-07/DPEA/2026" in teks
        assert "TANGGAPAN KHUSUS ATAS RPOJK REKAAN" in teks
        assert JUDUL_DRAFT_RAPI not in teks.split("Tanggal")[0]  # Hal bawaan tidak dipakai
        for kunci in ("yth", "dari", "sifat", "lampiran", "penandatangan_jabatan", "penandatangan_nama"):
            assert isian[kunci] in teks, kunci
        assert "NIP 198001012005011001" in teks
        assert "13 November 2026" in teks
        assert "Kepala Departemen Rekaan" not in teks


def test_e04_isian_kosong_pakai_surat_dan_placeholder(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(_ml_tanggapan(draft.id, None, []))

    resp = client.post(_url(draft.id))  # tanpa body
    assert resp.status_code == 200, resp.text
    teks = _rata(_teks_docx(resp.content))
    assert f"NOMOR {settings.cd_placeholder_nomor_cd}" in teks
    assert f"Tanggapan atas {JUDUL_DRAFT_RAPI}" in teks
    assert settings.cd_default_sifat in teks
    assert "(diisi manual)" not in teks  # tanggal memakai placeholder konfigurasi Catatan Dinas
    assert settings.cd_placeholder_tanggal in teks


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_e05_tanpa_pasal_berdampak_dan_tanpa_hal_lain(client: TestClient, db_session: Session, fmt: str):
    draft = _draft(db_session)
    _pasang_ml(_ml_tanggapan(draft.id, None, [], dengan_pasal=False, dengan_hal_lain=False))

    resp = client.post(_url(draft.id), json={"format": fmt})
    assert resp.status_code == 200, resp.text
    teks = _rata(_teks_docx(resp.content) if fmt == "docx" else _teks_pdf(resp.content))
    assert "Pokok Tanggapan" in teks
    assert "Hal Lain" not in teks
    assert "a. Pasal" not in teks
    assert PENUTUP in teks


# ---------------------------------------------------------------------------
# Penyaringan akses
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_e06_pembanding_nonpublik_disaring(client: TestClient, db_session: Session, fmt: str):
    draft = _draft(db_session)
    rahasia = _dok(db_session, JUDUL_RAHASIA, akses=KlasifikasiAkses.non_publik, nomor=NOMOR_RAHASIA)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(
        draft.id, {"document_id": rahasia.id, "judul": rahasia.title, "nomor": rahasia.regulation_number}, tercatat
    ))

    sudah = {"Pasal 5": "Sudah ditanggapi."}
    resp = client.post(_url(draft.id, "?profil=it"), json={"format": fmt, "sudah": sudah})
    assert resp.status_code == 200, resp.text
    assert resp.headers["x-tanggapan-harmonisasi-disaring"] == "true"

    assert len(tercatat) == 2
    assert tercatat[0].url.params.get("dengan_harmonisasi") == "true"
    assert tercatat[1].url.params.get("dengan_harmonisasi") == "false"
    assert tercatat[1].url.params.get("profil") == "it"
    assert json.loads(tercatat[1].content) == sudah

    teks = _rata(_teks_docx(resp.content) if fmt == "docx" else _teks_pdf(resp.content))
    assert _rata(CATATAN_AKSES_TANGGAPAN) in teks
    assert JUDUL_RAHASIA not in teks
    assert NOMOR_RAHASIA not in teks
    assert "Omega" not in teks
    assert "Kontradiktif" not in teks
    # catatan akses diletakkan setelah daftar pasal pada butir Pokok Tanggapan
    assert teks.index(USULAN_9) < teks.index(_rata(CATATAN_AKSES_TANGGAPAN)) < teks.index("Hal Lain")

    entri = _audit_ekspor(db_session, draft.id)
    assert len(entri) == 1
    assert entri[0].detail["harmonisasi_disaring"] is True


# ---------------------------------------------------------------------------
# Izin & validasi
# ---------------------------------------------------------------------------

def test_e07_tanpa_izin_ekspor_403(client: TestClient, db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    draft = _draft(db_session)
    pilot = _pengguna(db_session, PeranPengguna.pilot_user)
    analis = _pengguna(db_session, PeranPengguna.analis)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, None, tercatat))

    assert client.post(_url(draft.id), headers={"Authorization": f"Bearer {_token(pilot)}"}).status_code == 403
    assert client.post(_url(draft.id)).status_code == 401
    assert tercatat == []

    resp = client.post(_url(draft.id), headers={"Authorization": f"Bearer {_token(analis)}"})
    assert resp.status_code == 200
    entri = _audit_ekspor(db_session, draft.id)
    assert len(entri) == 1
    assert entri[0].user_id == analis.id


def test_e08_bukan_draft_422(client: TestClient, db_session: Session):
    korpus = _dok(db_session, "POJK Rekaan Korpus E08")
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(korpus.id, None, tercatat))

    resp = client.post(_url(korpus.id), json={})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "bukan_draft"
    assert tercatat == []
    assert _audit_ekspor(db_session, korpus.id) == []


def test_e09_profil_tak_dikenal_404(client: TestClient, db_session: Session):
    draft = _draft(db_session)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "profil PoV 'xyz' tidak dikenal (tersedia: it, hukum_internal)"})

    _pasang_ml(handler)
    resp = client.post(_url(draft.id, "?profil=xyz"), json={})
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "profil_tidak_dikenal"
    assert "hukum_internal" not in resp.text
    assert _audit_ekspor(db_session, draft.id) == []


@pytest.mark.parametrize(
    "body, potongan",
    [
        ({"nomor_cd": "A" * 61}, "melebihi batas maksimum 60"),
        ({"hal": "H" * 301}, "melebihi batas maksimum 300"),
        ({"penandatangan_nip": "9" * 31}, "melebihi batas maksimum 30"),
        ({"format": "xlsx"}, "tidak didukung"),
        ({"sudah": {"Pasal 5": "x" * 4001}}, "sudah_tidak_valid"),
        ({"sudah": {"P" * 41: "x"}}, "sudah_tidak_valid"),
    ],
    ids=["nomor_cd", "hal", "nip", "format", "sudah_nilai", "sudah_kunci"],
)
def test_e10_isian_melebihi_batas_422(client: TestClient, db_session: Session, body, potongan):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, None, tercatat))

    resp = client.post(_url(draft.id), json=body)
    assert resp.status_code == 422
    assert potongan in resp.text
    assert tercatat == []


def test_e11_profil_terlalu_panjang_dan_karakter_kontrol(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    tercatat: list[httpx.Request] = []
    _pasang_ml(_ml_tanggapan(draft.id, None, tercatat))

    assert client.post(_url(draft.id, f"?profil={'a' * 65}"), json={}).status_code == 422
    assert tercatat == []

    resp = client.post(_url(draft.id), json={"nomor_cd": "CD-01\x00\x08/DPEA/2026", "penandatangan_nama": "Budi\x07 Rekaan"})
    assert resp.status_code == 200
    teks = _teks_docx(resp.content)
    assert "CD-01/DPEA/2026" in teks
    assert "Budi Rekaan" in teks


# ---------------------------------------------------------------------------
# Galat ML
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "galat, status_harap, kode",
    [
        (httpx.ReadTimeout("habis"), 504, "layanan_analisa_timeout"),
        (httpx.ConnectError("ditolak"), 503, "layanan_analisa_tidak_tersedia"),
    ],
    ids=["timeout", "tidak_terjangkau"],
)
def test_e12_galat_jaringan_ml(client: TestClient, db_session: Session, galat, status_harap, kode):
    draft = _draft(db_session)

    def handler(request: httpx.Request) -> httpx.Response:
        raise galat

    _pasang_ml(handler)
    resp = client.post(_url(draft.id), json={})
    assert resp.status_code == status_harap
    assert resp.json()["detail"]["code"] == kode


def test_e13_ml_5xx_dan_laporan_tanpa_surat(client: TestClient, db_session: Session):
    draft = _draft(db_session)

    _pasang_ml(lambda request: httpx.Response(500, json={"detail": "galat internal ML"}))
    resp = client.post(_url(draft.id), json={})
    assert resp.status_code == 500
    assert resp.json() == {"detail": "galat internal ML"}

    _pasang_ml(lambda request: httpx.Response(200, json={"versi": "0.1-rekaan", "pasal_berdampak": []}))
    resp = client.post(_url(draft.id), json={})
    assert resp.status_code == 502
    assert resp.json()["detail"]["code"] == "surat_tidak_tersedia"
    assert _audit_ekspor(db_session, draft.id) == []


# ---------------------------------------------------------------------------
# Audit & CORS
# ---------------------------------------------------------------------------

def test_e14_audit_tanpa_nilai_isian_form(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(_ml_tanggapan(draft.id, None, []))

    nama_rahasia = "Prof. Dr. Penandatangan Rekaan, S.H."
    nip_rahasia = "199912312020011999"
    hal_rahasia = "Hal Rahasia Rekaan Tanggapan"
    resp = client.post(
        _url(draft.id, "?profil=it"),
        json={
            "format": "pdf",
            "penandatangan_nama": nama_rahasia,
            "penandatangan_nip": nip_rahasia,
            "hal": hal_rahasia,
            "sudah": {"Pasal 5": "Teks tanggapan analis rekaan yang tidak dicatat."},
        },
    )
    assert resp.status_code == 200

    entri = _audit_ekspor(db_session, draft.id)
    assert len(entri) == 1
    detail = entri[0].detail
    assert detail == {
        "document_id": draft.id,
        "profil": "it",
        "format": "pdf",
        "harmonisasi_disaring": False,
        "jumlah_pasal": 2,
    }
    isi = json.dumps(detail, ensure_ascii=False)
    for rahasia in (nama_rahasia, nip_rahasia, hal_rahasia, "tidak dicatat"):
        assert rahasia not in isi


def test_e15_cors_expose_header_disaring(client: TestClient, db_session: Session):
    draft = _draft(db_session)
    _pasang_ml(_ml_tanggapan(draft.id, None, []))

    resp = client.post(_url(draft.id), json={}, headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    expose = (resp.headers.get("access-control-expose-headers") or "").lower()
    assert "x-tanggapan-harmonisasi-disaring" in expose
    assert "content-disposition" in expose
    assert "x-catatan-dinas-ai" in expose
