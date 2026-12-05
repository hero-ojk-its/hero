"""
tests/test_identitas_koreksi.py
Temuan UAT Fase 1-2 No 1: Koreksi Metadata harus menghitung ulang identitas untuk SEMUA jenis regulasi.
- fallback_identity_key = identitas kanonik lapisan data (salinan pipeline/hero/graph/identity.py).
- Koreksi metadata KMK/PBI/Bapepam/UU/SEBI mengisi identity_key; relasi yang sudah ada tampil; status dihitung ulang.
- Kunci OJK tidak berubah untuk data konsisten; pergeseran pada data tidak konsisten = kunci pipeline, dan tercatat
  di audit UPDATE_METADATA + log INFO.
- Tes sinkron: modul backend dibandingkan dengan pipeline (dimuat lewat importlib dari berkas, tanpa paket `hero`).
Data rekaan.
"""
import ast
import importlib.util
import logging
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.services import identitas_regulasi
from app.services.audit_service import UPDATE_METADATA
from app.services.identitas_regulasi import ref_for_record
from app.services.identity_service import fallback_identity_key
from app.services.storage_service import StorageService
from tests.conftest import make_pdf

IDENTITY_PIPELINE = Path(__file__).resolve().parents[2] / "pipeline" / "hero" / "graph" / "identity.py"
INTERNAL = {"X-Internal-API-Key": None}

# (jenis, nomor, tahun) -> kunci yang diharapkan (sama dengan pipeline)
CONTOH_KUNCI = [
    ("KMK", "426/KMK.06/2003", 2003, "KMK|426|2003"),
    ("Keputusan Menteri Keuangan", "426/KMK.06/2003", 2003, "KMK|426|2003"),
    ("PBI", "7/1/PBI/2005", 2005, "PBI|7/1|2005"),
    ("PBI", "8/5/PBI/2006", None, "PBI|8/5|2006"),
    ("BAPEPAM", "KEP-208/BL/2012", 2012, "BAPEPAM|KEP-208/BL|2012"),
    ("Keputusan Ketua Bapepam-LK", "KEP-208/BL/2012", None, "BAPEPAM|KEP-208/BL|2012"),
    ("BAPEPAM", "PER-01/BL/2012", 2012, "BAPEPAM|PER-01/BL|2012"),
    ("UU", "21 Tahun 2011", 2011, "UU|21|2011"),
    ("UU", "21", 2011, "UU|21|2011"),
    ("SEBI", "13/15/DPbS", 2011, "SEBI|13/15/DPBS|2011"),
    ("SEBI", "15/26/DPbS", None, "SEBI|15/26/DPBS|2013"),
    ("PMK", "1/PMK.010/2019", 2019, "PMK|1|2019"),
    ("PADG", "21/9/PADG/2019", 2019, "PADG|21/9|2019"),
]
# Jenis OJK, data konsisten: kunci SAMA seperti fallback lama (regresi).
CONTOH_OJK_TETAP = [
    ("POJK", "11/POJK.03/2022", None, "POJK|11|2022"),
    ("POJK", "11/POJK.03/2022", 2022, "POJK|11|2022"),
    ("pojk", "36 Tahun 2024", None, "POJK|36|2024"),
    ("POJK", "5", 2020, "POJK|5|2020"),
    ("POJK", "11A", 2022, "POJK|11|2022"),
    ("POJK", "59/POJK/.04/2016", None, "POJK|59|2016"),
    ("SEOJK", "3/SEOJK.03/2023", None, "SEOJK|3|2023"),
    ("SEOJK", "10.SEOJK.03/2014", 2014, "SEOJK|10|2014"),
    ("PADK", "2/PADK.04/2023", None, "PADK|2|2023"),
    ("SEDK", "1/SEDK.04/2022", 2022, "SEDK|1|2022"),
    ("PDK", "5 Tahun 2015", None, "PDK|5|2015"),
    ("KDK", "2/KDK.01/2016", 2016, "KDK|2|2016"),
    ("KDK", "13 Tahun 2020", 2020, "KDK|13|2020"),
]
# Empat kasus "bergeser" (data tidak konsisten) dari perbandingan Bagian 1: kini = pipeline.
CONTOH_BERGESER = [
    ("POJK", "11/POJK.03/2022", 2021, "POJK|11|2022"),   # lama: POJK|11|2021 (tahun kolom)
    ("POJK", "3/SEOJK.03/2023", 2023, "SEOJK|3|2023"),   # lama: POJK|3|2023 (jenis kolom)
    ("SEOJK", "11/POJK.03/2022", 2022, "POJK|11|2022"),  # lama: SEOJK|11|2022
    (" POJK ", "11", 2022, "POJK|11|2022"),              # jenis dipangkas: tanpa spasi
]
CONTOH_NONE = [
    ("POJK", None, 2020),
    ("POJK", "", 2020),
    ("POJK", "   ", 2020),
    ("UU", "tanpa angka", 2011),
    ("POJK", "11", None),
    ("KDK", "KEP-38/D.01/2017", 2017),
    (None, "11", 2022),
]


@pytest.fixture(autouse=True)
def _kunci_internal():
    INTERNAL["X-Internal-API-Key"] = settings.internal_api_key


def _seed(db: Session, storage: StorageService, judul: str, *, jenis=None, nomor=None, tahun=None,
          identity_key=None, page_count=None, status=StatusPemrosesan.terindeks, lampiran=False) -> Document:
    isi = make_pdf(f"Isi rekaan {judul}")
    doc = Document(
        title=judul,
        regulation_type=jenis,
        regulation_number=nomor,
        regulation_year=tahun,
        release_date=date(tahun, 1, 1) if tahun else None,
        file_path_pdf=storage.save_pdf(isi, filename_hint=f"{judul.replace(' ', '_').lower()}.pdf", subdir="pdf/_inbox"),
        file_hash=f"hash_{judul.replace(' ', '_').lower()}",
        file_size_bytes=len(isi),
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=status,
        is_active=True,
        identity_key=identity_key,
        page_count=page_count,
        is_attachment=lampiran,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _koreksi(client: TestClient, doc_id: int, **isian) -> dict:
    r = client.patch(f"/api/v1/documents/{doc_id}/metadata", json=isian)
    assert r.status_code == 200, r.text
    return r.json()


def _versi(client: TestClient, doc_id: int) -> dict:
    r = client.get(f"/api/v1/documents/{doc_id}/versi")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------------------
# fallback_identity_key
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("jenis,nomor,tahun,kunci", CONTOH_KUNCI + CONTOH_OJK_TETAP + CONTOH_BERGESER)
def test_i01_fallback_semua_jenis(jenis, nomor, tahun, kunci):
    assert fallback_identity_key(jenis, nomor, tahun) == kunci


@pytest.mark.parametrize("jenis,nomor,tahun", CONTOH_NONE)
def test_i02_fallback_none(jenis, nomor, tahun):
    assert fallback_identity_key(jenis, nomor, tahun) is None


def test_i03_tahun_teks_dan_pangkas():
    assert fallback_identity_key("POJK", "11", "2022") == "POJK|11|2022"
    assert fallback_identity_key("POJK", "  11/POJK.03/2022  ", None) == "POJK|11|2022"
    assert fallback_identity_key(" UU ", " 21 ", " 2011 ") == "UU|21|2011"
    assert fallback_identity_key("POJK", "11", "bukan tahun") is None


# ---------------------------------------------------------------------------
# Koreksi metadata
# ---------------------------------------------------------------------------
def test_i04_koreksi_kmk_mengisi_kunci_relasi_dan_status(client: TestClient, db_session: Session, test_storage):
    """Temuan UAT No 1: KMK 426/KMK.06/2003 — relasi rekaan dikirim SEBELUM koreksi, tampil SESUDAH koreksi."""
    pencabut = _seed(db_session, test_storage, "KMK Pencabut Rekaan", jenis="KMK", nomor="500/KMK.06/2005",
                     tahun=2005, identity_key="KMK|500|2005")
    doc = _seed(db_session, test_storage, "KMK Rekaan Dikoreksi", jenis="Keputusan", nomor="426", tahun=None)
    assert doc.identity_key is None and _versi(client, doc.id)["identity_key_kosong"] is True

    r = client.post("/api/v1/internal/relations", headers=INTERNAL, json={
        "relations": [{"src": "KMK|500|2005", "dst": "KMK|426|2003", "rel": "mencabut", "sebagian": False}]})
    assert r.status_code == 200, r.text
    db_session.refresh(doc)
    assert doc.status_keberlakuan == StatusKeberlakuan.berlaku  # belum tersambung: kunci kosong

    data = _koreksi(client, doc.id, regulation_type="KMK", regulation_number="426/KMK.06/2003", regulation_year=2003)
    assert data["identity_key"] == "KMK|426|2003" == ref_for_record("KMK", "426/KMK.06/2003", 2003).key

    v = _versi(client, doc.id)
    assert v["identity_key_kosong"] is False and v["identity_key"] == "KMK|426|2003"
    assert v["jumlah_relasi"] == 1
    assert [(x["key"], x["document_id"]) for x in v["dicabut_oleh"]] == [("KMK|500|2005", pencabut.id)]
    assert v["status_keberlakuan"] == "dicabut" and v["status_source"] == "relasi"
    db_session.refresh(doc)
    assert doc.status_keberlakuan == StatusKeberlakuan.dicabut
    # sisi pencabut juga melihat dokumen ini
    assert [x["document_id"] for x in _versi(client, pencabut.id)["mencabut"]] == [doc.id]


@pytest.mark.parametrize("jenis,nomor,tahun,kunci", [
    ("PBI", "7/1/PBI/2005", 2005, "PBI|7/1|2005"),
    ("BAPEPAM", "KEP-208/BL/2012", 2012, "BAPEPAM|KEP-208/BL|2012"),
    ("BAPEPAM", "PER-01/BL/2012", 2012, "BAPEPAM|PER-01/BL|2012"),
    ("UU", "21 Tahun 2011", 2011, "UU|21|2011"),
    ("SEBI", "13/15/DPbS", 2011, "SEBI|13/15/DPBS|2011"),
])
def test_i05_koreksi_jenis_lain(client: TestClient, db_session: Session, test_storage, jenis, nomor, tahun, kunci):
    doc = _seed(db_session, test_storage, f"Rekaan {jenis} {tahun}", jenis="Lainnya", nomor="tanpa nomor")
    data = _koreksi(client, doc.id, regulation_type=jenis, regulation_number=nomor, regulation_year=tahun)
    assert data["identity_key"] == kunci == ref_for_record(jenis, nomor, tahun).key
    assert _versi(client, doc.id)["identity_key_kosong"] is False


def test_i06_koreksi_ojk_kunci_tetap(client: TestClient, db_session: Session, test_storage):
    """Regresi: data OJK konsisten menghasilkan kunci yang sama seperti sebelum perubahan."""
    doc = _seed(db_session, test_storage, "POJK Rekaan", jenis="POJK", nomor="11", tahun=2022, identity_key="POJK|11|2022")
    data = _koreksi(client, doc.id, regulation_number="11/POJK.03/2022")
    assert data["identity_key"] == "POJK|11|2022"
    jejak = db_session.query(AuditLog).filter(AuditLog.action == UPDATE_METADATA,
                                              AuditLog.target_resource == f"document:{doc.id}").one()
    assert "identity_key" not in jejak.detail["before"]  # kunci tidak berubah -> tidak dicatat


def test_i07_pergeseran_tercatat_di_audit_dan_log(client: TestClient, db_session: Session, test_storage, caplog):
    """Tahun kolom != tahun di nomor: kunci = pipeline (tahun di nomor); lama & baru tercatat."""
    doc = _seed(db_session, test_storage, "POJK Tahun Beda Rekaan", jenis="POJK", nomor="11", tahun=2021,
                identity_key="POJK|11|2021")
    with caplog.at_level(logging.INFO, logger="hero"):
        data = _koreksi(client, doc.id, regulation_number="11/POJK.03/2022", regulation_year=2021)
    assert data["identity_key"] == "POJK|11|2022" == ref_for_record("POJK", "11/POJK.03/2022", 2021).key

    jejak = (db_session.query(AuditLog)
             .filter(AuditLog.action == UPDATE_METADATA, AuditLog.target_resource == f"document:{doc.id}").one())
    assert jejak.detail["before"]["identity_key"] == "POJK|11|2021"
    assert jejak.detail["after"]["identity_key"] == "POJK|11|2022"
    pesan = [r.getMessage() for r in caplog.records if "[Identitas]" in r.getMessage()]
    assert pesan == [f"[Identitas] Koreksi metadata dokumen ID {doc.id}: identity_key 'POJK|11|2021' -> 'POJK|11|2022'"]


def test_i08_audit_dari_none_ke_terisi_dan_sebaliknya(client: TestClient, db_session: Session, test_storage):
    doc = _seed(db_session, test_storage, "UU Rekaan Audit", jenis="UU", nomor="tanpa nomor")
    _koreksi(client, doc.id, regulation_number="21 Tahun 2011", regulation_year=2011)
    _koreksi(client, doc.id, regulation_number="tanpa angka")
    jejak = (db_session.query(AuditLog)
             .filter(AuditLog.action == UPDATE_METADATA, AuditLog.target_resource == f"document:{doc.id}")
             .order_by(AuditLog.id).all())
    assert [(j.detail["before"]["identity_key"], j.detail["after"]["identity_key"]) for j in jejak] == [
        (None, "UU|21|2011"), ("UU|21|2011", None)]


def test_i09_nomor_kosong_dan_lampiran_tetap_none(client: TestClient, db_session: Session, test_storage):
    doc = _seed(db_session, test_storage, "KMK Tanpa Nomor Rekaan", jenis="POJK", nomor="11", tahun=2022,
                identity_key="POJK|11|2022")
    assert _koreksi(client, doc.id, regulation_type="KMK", regulation_number=None)["identity_key"] is None
    assert _versi(client, doc.id)["identity_key_kosong"] is True

    lamp = _seed(db_session, test_storage, "Lampiran KMK Rekaan", jenis="KMK", nomor="1", tahun=2003, lampiran=True)
    data = _koreksi(client, lamp.id, regulation_number="426/KMK.06/2003", regulation_year=2003)
    assert data["identity_key"] is None
    db_session.refresh(lamp)
    assert lamp.identity_key is None


def test_i10_duplikat_identitas_non_ojk(client: TestClient, db_session: Session, test_storage):
    """Aturan duplikasi KONTRAK berlaku juga untuk non-OJK: page_count terbanyak menang, yang kalah nonaktif."""
    pemenang = _seed(db_session, test_storage, "UU 21 2011 Rekaan A", jenis="UU", nomor="21 Tahun 2011", tahun=2011,
                     identity_key="UU|21|2011", page_count=40)
    calon = _seed(db_session, test_storage, "UU 21 2011 Rekaan B", jenis="UU", nomor="tanpa nomor", page_count=12)
    data = _koreksi(client, calon.id, regulation_number="21 Tahun 2011", regulation_year=2011)
    assert data["identity_key"] == "UU|21|2011"
    assert data["duplikat"] is not None and data["is_active"] is False
    db_session.refresh(calon)
    db_session.refresh(pemenang)
    assert calon.is_active is False and calon.duplicate_of_id == pemenang.id
    assert pemenang.is_active is True and pemenang.duplicate_of_id is None


def test_i11_kunci_identitas_pipeline_tetap_diutamakan(client: TestClient, db_session: Session, test_storage):
    """Endpoint internal ekstraksi: kunci_identitas kiriman pipeline menang atas cadangan backend."""
    doc = _seed(db_session, test_storage, "KMK Internal Rekaan", jenis="KMK", nomor="426/KMK.06/2003", tahun=2003)
    r = client.patch(f"/api/v1/internal/documents/{doc.id}/extraction?force=true", headers=INTERNAL,
                     json={"kunci_identitas": "KMK|426|2003X", "full_text": "Teks rekaan."})
    assert r.status_code == 200, r.text
    db_session.refresh(doc)
    assert doc.identity_key == "KMK|426|2003X"

    lain = _seed(db_session, test_storage, "PBI Internal Rekaan", jenis="PBI", nomor="7/1/PBI/2005", tahun=2005)
    r = client.patch(f"/api/v1/internal/documents/{lain.id}/extraction?force=true", headers=INTERNAL,
                     json={"full_text": "Teks rekaan."})
    assert r.status_code == 200, r.text
    db_session.refresh(lain)
    assert lain.identity_key == "PBI|7/1|2005"  # tanpa kiriman: cadangan kini juga untuk non-OJK


# ---------------------------------------------------------------------------
# Tes sinkron dengan pipeline (berkas dimuat lewat importlib, paket `hero` tidak diimpor)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def identitas_pipeline():
    if not IDENTITY_PIPELINE.exists():
        pytest.skip(f"{IDENTITY_PIPELINE} tidak ditemukan (checkout tanpa folder pipeline/); tes sinkron dilewati")
    nama = "_pipeline_graph_identity_sinkron"
    spec = importlib.util.spec_from_file_location(nama, IDENTITY_PIPELINE)
    modul = importlib.util.module_from_spec(spec)
    sys.modules[nama] = modul  # dataclass butuh modulnya terdaftar
    try:
        spec.loader.exec_module(modul)
        yield modul
    finally:
        sys.modules.pop(nama, None)


SINKRON = (
    [(j, n, y) for j, n, y, _ in CONTOH_KUNCI + CONTOH_OJK_TETAP + CONTOH_BERGESER]
    + [(j, n, y) for j, n, y in CONTOH_NONE if not (isinstance(n, str) and n != n.strip())]
    + [
        ("UUD", "1945", 1945), ("UU", "Undang-Undang Nomor 4 Tahun 2023", None), ("PP", "Nomor 9 Tahun 2018", None),
        ("PERPU", "1 Tahun 2020", 2020), ("PERPRES", "82 Tahun 2016", 2016), ("KEPPRES", "40 Tahun 2004", None),
        ("SKDIR", "31/147/KEP/DIR", 1998), ("SK Direksi", "32/52/KEP/DIR", None), ("SEBI", "13/15/DPbS", None),
        ("SEBI", "4/3/UPPB", None), ("PADG", "21/9/PADG/2019", None), ("PBI", "8/5/PBI/2006", 2006),
        ("PBI", "Nomor 7/1/PBI/2005", None), ("PMK", "Nomor 1/PMK.010/2019", None), ("KMK", "KMK 426/KMK.06/2003", None),
        ("BAPEPAM", "Kep-208/BL/2012", None), ("BAPEPAM", "PER- 07 /BL/2012", None), ("POJK", "11/POJK.03 Tahun 2022", None),
        ("SPEOJK", "1/SPEOJK.07/2018", None), ("PADK", "1/PADKINT/2021", 2021), ("SEOJK", "3 /SEOJK.03/2023", None),
        ("UU", "8 Tahun 1995 tentang Pasar Modal Nomor 99 Tahun 2001", None), ("UU", "21A", 2011),
        ("Peraturan Otoritas Jasa Keuangan", "11", 2022), ("POJK", "11", 22), (None, "426/KMK.06/2003", None),
        ("Surat Edaran Bank Indonesia", "15/26/DPbS", 2013), ("PBI", "8/5/PBI/2006", None),
    ]
)


def test_i12_jumlah_contoh_sinkron():
    assert len(SINKRON) >= 40


@pytest.mark.parametrize("jenis,nomor,tahun", SINKRON)
def test_i13_sinkron_ref_for_record(identitas_pipeline, jenis, nomor, tahun):
    lokal, pipa = ref_for_record(jenis, nomor, tahun), identitas_pipeline.ref_for_record(jenis, nomor, tahun)
    assert (lokal.key if lokal else None) == (pipa.key if pipa else None)
    # fallback memangkas jenis/nomor lebih dulu (" POJK " -> "POJK"), selebihnya = pipeline
    pangkas = identitas_pipeline.ref_for_record(jenis.strip() if jenis else jenis, nomor.strip() if nomor else nomor, tahun)
    assert fallback_identity_key(jenis, nomor, tahun) == (pangkas.key if pangkas else None)


def test_i14_sinkron_ast_modul(identitas_pipeline):
    """Salinan harus identik dengan pipeline (komentar diabaikan): ubah di pipeline, lalu salin ulang."""
    lokal = ast.parse(Path(identitas_regulasi.__file__).read_text(encoding="utf-8"))
    pipa = ast.parse(IDENTITY_PIPELINE.read_text(encoding="utf-8"))
    assert ast.dump(lokal) == ast.dump(pipa)
