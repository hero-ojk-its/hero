"""
tests/test_bidang_baku.py
Issue #275 (audit Data/ML 3 Des 2026 §3.3): nilai `bidang` disatukan ke KODE kategori baku.
- normalisasi_bidang: ragam nilai produksi -> kode; nilai asing apa adanya; idempoten.
- _detect_sector / extract-metadata mengembalikan kode.
- Jalur tulis (unggah manual, PATCH metadata, endpoint internal) menyimpan kode.
- Tes sinkron dengan pipeline/config/kategori.yaml dan `_ALIAS_BIDANG` di classify.py (dibaca, TIDAK diimpor).
Data rekaan.
"""
import ast
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import Document
from app.services import bidang_baku
from app.services.bidang_baku import (
    ALIAS_BIDANG,
    KATEGORI_BIDANG,
    KODE_BIDANG,
    label_bidang,
    normalisasi_bidang,
)
from app.services.metadata_extraction_service import _detect_sector, extract_metadata_from_text
from tests.conftest import make_pdf

PIPELINE = Path(__file__).resolve().parents[2] / "pipeline"
KATEGORI_YAML = PIPELINE / "config" / "kategori.yaml"
CLASSIFY_PY = PIPELINE / "hero" / "kb" / "classify.py"

RAGAM = {
    "iknb": "iknb",
    "IKNB": "iknb",
    "IKNB (Sebelum UU Nomor 4 Tahun 2023)": "iknb",
    "Perasuransian, Penjaminan, dan Dana Pensiun": "iknb",
    "Perasuransian , Penjaminan , dan Dana Pensiun": "iknb",
    "Lembaga Pembiayaan,Perusahaan Modal Ventura,Lembaga Keuangan Mikro,dan Lembaga Jasa Keuangan Lainnya": "iknb",
    "Lembaga Pembiayaan, Perusahaan Modal Ventura, Lembaga Keuangan Mikro, dan Lembaga Jasa Keuangan Lainnya": "iknb",
    "Industri Keuangan Non-Bank": "iknb",
    "Asuransi": "iknb",
    "Perasuransian": "iknb",
    "Dana Pensiun": "iknb",
    "Fintech": "iknb",
    "PVML": "iknb",
    "PPDP": "iknb",
    "Pasar Modal": "pasar-modal",
    "Pasar Modal, Keuangan Derivatif, dan Bursa Karbon": "pasar-modal",
    "Pasar Modal, Derivatif & Bursa Karbon": "pasar-modal",
    "Perbankan": "perbankan",
    "PERBANKAN": "perbankan",
    "Perbankan; Syariah": "perbankan",
    "Tata Kelola IT & AI": "teknologi-informasi",
    "Tata Kelola IT dan AI": "teknologi-informasi",
    "Teknologi Informasi": "teknologi-informasi",
    "Inovasi Teknologi Sektor Keuangan, Aset Keuangan Digital dan Aset Kripto": "teknologi-informasi",
    "APU-PPT": "apu-ppt",
    "APU PPT": "apu-ppt",
    "apu/ppt": "apu-ppt",
    "EPK": "perlindungan-konsumen",
    "Perilaku Pelaku Usaha Jasa Keuangan, Edukasi dan Pelindungan Konsumen": "perlindungan-konsumen",
    "Tata Kelola & Manajemen Risiko": "tata-kelola",
    "Kelembagaan OJK": "kelembagaan",
    "  Perbankan  ": "perbankan",
}

FORM_KB = {"document_role": "corpus_eksisting", "access_classification": "publik"}


def _pdf_teks(baris) -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    y = 800
    for teks in baris:
        c.setFont("Helvetica", 9)
        c.drawString(40, y, teks)
        y -= 16
    c.showPage()
    c.save()
    return b.getvalue()


# ---------------------------------------------------------------------------
# normalisasi_bidang
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("nilai,kode", list(RAGAM.items()), ids=list(RAGAM))
def test_b01_ragam_nilai_menjadi_kode(nilai, kode):
    assert normalisasi_bidang(nilai) == kode


@pytest.mark.parametrize("kode", KODE_BIDANG)
def test_b02_kode_sendiri_dan_idempoten(kode):
    assert normalisasi_bidang(kode) == kode
    assert normalisasi_bidang(kode.upper()) == kode
    assert normalisasi_bidang(normalisasi_bidang(kode)) == kode


@pytest.mark.parametrize("nilai", [None, "", "   ", "\t\n"])
def test_b03_kosong_menjadi_none(nilai):
    assert normalisasi_bidang(nilai) is None


def test_b04_nilai_asing_apa_adanya():
    assert normalisasi_bidang("Sektor Rekaan") == "Sektor Rekaan"
    assert normalisasi_bidang("  Sektor   Rekaan ") == "Sektor Rekaan"  # hanya spasi dirapikan
    assert normalisasi_bidang("BMKS") == "BMKS"
    assert normalisasi_bidang("lain-lain") == "lain-lain"  # kategori_default pipeline, bukan nilai tulis backend
    # "A; B": hanya segmen pertama yang dinormalkan; bila segmen pertama asing, nilai utuh dipertahankan
    assert normalisasi_bidang("Syariah; Perbankan") == "Syariah; Perbankan"
    assert normalisasi_bidang("Asuransi;Syariah") == "iknb"


@pytest.mark.parametrize("nilai", list(RAGAM) + ["Sektor Rekaan", "Syariah; Perbankan", "  A  B "])
def test_b05_idempoten(nilai):
    sekali = normalisasi_bidang(nilai)
    assert normalisasi_bidang(sekali) == sekali


def test_b06_label_bidang():
    assert label_bidang("iknb") == "Industri Keuangan Non-Bank"
    assert label_bidang("pasar-modal") == "Pasar Modal, Derivatif & Bursa Karbon"
    assert label_bidang("Sektor Rekaan") is None and label_bidang(None) is None
    assert len(KATEGORI_BIDANG) == 8 and "lain-lain" not in KODE_BIDANG


# ---------------------------------------------------------------------------
# Deteksi sektor (extract-metadata)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("teks,kode", [
    ("Ketentuan bagi bank umum rekaan", "perbankan"),
    ("Penawaran efek oleh emiten rekaan di pasar modal", "pasar-modal"),
    ("Penyelenggaraan usaha perasuransian dan dana pensiun rekaan", "iknb"),
    ("Layanan pendanaan bersama berbasis fintech rekaan", "iknb"),
    ("Penerapan keamanan siber dan sistem elektronik rekaan", "teknologi-informasi"),
    ("Resep nasi goreng rekaan", None),
])
def test_b07_detect_sector_mengembalikan_kode(teks, kode):
    assert _detect_sector(teks) == kode
    assert extract_metadata_from_text(f"PERATURAN REKAAN\nTENTANG {teks}")["bidang"] == kode


def test_b08_endpoint_extract_metadata_mengembalikan_kode(client: TestClient):
    isi = _pdf_teks([
        "PERATURAN OTORITAS JASA KEUANGAN NOMOR 9/POJK.05/2026",
        "TENTANG PENYELENGGARAAN USAHA PERASURANSIAN REKAAN",
        "Pasal 1",
        "Dalam peraturan ini yang dimaksud dengan perusahaan asuransi adalah perusahaan rekaan yang menjalankan usaha.",
    ])
    r = client.post("/api/v1/documents/extract-metadata", files={"file": ("rekaan.pdf", isi, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["bidang"] == "iknb"


# ---------------------------------------------------------------------------
# Jalur tulis
# ---------------------------------------------------------------------------
def _unggah(client: TestClient, nama: str, bidang: str) -> int:
    r = client.post("/api/v1/ingest/upload-pdf", data={**FORM_KB, "bidang": bidang},
                    files=[("files", (nama, make_pdf(f"PDF {nama}"), "application/pdf"))])
    assert r.status_code == 200, r.text
    rinci = r.json()["details"][0]
    assert rinci["status"] == "success", rinci
    return rinci["document_id"]


@pytest.mark.parametrize("bidang,tersimpan", [
    ("Asuransi", "iknb"),
    ("IKNB (Sebelum UU Nomor 4 Tahun 2023)", "iknb"),
    ("Pasar Modal", "pasar-modal"),
    ("  Sektor   Rekaan ", "Sektor Rekaan"),
])
def test_b09_unggah_manual_menyimpan_kode(client: TestClient, db_session: Session, bidang, tersimpan):
    doc_id = _unggah(client, "b09.pdf", bidang)
    assert db_session.get(Document, doc_id).bidang == tersimpan
    r = client.get(f"/api/v1/documents/{doc_id}")
    assert r.status_code == 200 and r.json()["bidang"] == tersimpan


def test_b10_patch_metadata_menyimpan_kode(client: TestClient, db_session: Session):
    doc_id = _unggah(client, "b10.pdf", "Perbankan")
    doc = db_session.get(Document, doc_id)
    assert doc.bidang == "perbankan"

    for kirim, tersimpan in (("Asuransi", "iknb"), ("Sektor Rekaan", "Sektor Rekaan"), ("Fintech", "iknb")):
        r = client.patch(f"/api/v1/documents/{doc_id}/metadata", json={"bidang": kirim})
        assert r.status_code == 200, r.text
        db_session.refresh(doc)
        assert doc.bidang == tersimpan, kirim
        assert r.json()["bidang"] == tersimpan

    # nilai yang sama secara kode (label lain) bukan perubahan
    r = client.patch(f"/api/v1/documents/{doc_id}/metadata", json={"bidang": "IKNB"})
    assert r.status_code == 200 and "bidang" not in (r.json().get("changed_fields") or [])
    db_session.refresh(doc)
    assert doc.bidang == "iknb"


def test_b11_endpoint_internal_menyimpan_kode(client: TestClient, db_session: Session):
    doc_id = _unggah(client, "b11.pdf", "")
    assert db_session.get(Document, doc_id).bidang is None
    for kirim, tersimpan in (("Perasuransian , Penjaminan , dan Dana Pensiun", "iknb"),
                             ("Sektor Rekaan", "Sektor Rekaan"), ("pasar-modal", "pasar-modal")):
        r = client.patch(
            f"/api/v1/internal/documents/{doc_id}/extraction?force=true",
            json={"sektor": kirim, "full_text": "Teks lengkap rekaan."},
            headers={"X-Internal-API-Key": settings.internal_api_key},
        )
        assert r.status_code == 200, r.text
        doc = db_session.get(Document, doc_id)
        db_session.refresh(doc)
        assert doc.bidang == tersimpan, kirim


def test_b12_laporan_bidang_baca_saja(client: TestClient, db_session: Session):
    from scripts.laporan_bidang import kumpulkan, tidak_dikenali

    _unggah(client, "b12a.pdf", "Asuransi")
    _unggah(client, "b12b.pdf", "Sektor Rekaan")
    baris = kumpulkan(db_session)
    assert ("iknb", 1, "iknb") in baris and ("Sektor Rekaan", 1, "Sektor Rekaan") in baris
    assert tidak_dikenali([("Fintech", 3, "iknb"), ("Sektor Rekaan", 1, "Sektor Rekaan"), (None, 2, None)]) == [
        ("Sektor Rekaan", 1, "Sektor Rekaan")]


# ---------------------------------------------------------------------------
# Filter daftar/pencarian KB: label lama juga mencocokkan kodenya
# ---------------------------------------------------------------------------
@pytest.fixture
def dokumen_filter(client: TestClient, db_session: Session):
    """Tiga dokumen berjudul 'Regulasi Rekaan …': kode baru, label LAMA (data belum dinormalkan), dan nilai asing."""
    ids = {}
    for kunci, bidang in (("kode", "Pasar Modal"), ("lama", "Pasar Modal"), ("asing", "Sektor Rekaan"),
                          ("lain", "Perbankan")):
        r = client.post("/api/v1/ingest/upload-pdf",
                        data={**FORM_KB, "bidang": bidang, "title": f"Regulasi Rekaan {kunci.capitalize()}"},
                        files=[("files", (f"{kunci}.pdf", make_pdf(f"PDF filter {kunci}"), "application/pdf"))])
        assert r.status_code == 200, r.text
        ids[kunci] = r.json()["details"][0]["document_id"]
    lama = db_session.get(Document, ids["lama"])
    lama.bidang = "Pasar Modal"  # tiru baris produksi lama yang ditulis sebelum #275
    db_session.commit()
    assert db_session.get(Document, ids["kode"]).bidang == "pasar-modal"
    return ids


def _cari(client: TestClient, **params) -> set:
    r = client.get("/api/v1/documents/", params={"limit": 100, **params})
    assert r.status_code == 200, r.text
    return {d["id"] for d in r.json()["items"]}


@pytest.mark.parametrize("q", [None, "rekaan"], ids=["tanpa_q", "dengan_q"])
def test_b16_filter_label_lama_menemukan_kode_dan_data_lama(client: TestClient, dokumen_filter, q):
    ids, extra = dokumen_filter, ({"q": q} if q else {})
    assert _cari(client, bidang="Pasar Modal", **extra) == {ids["kode"], ids["lama"]}
    assert _cari(client, bidang="pasar-modal", **extra) == {ids["kode"]}
    assert _cari(client, bidang="Sektor Rekaan", **extra) == {ids["asing"]}  # tidak dikenali: hanya ILIKE
    assert _cari(client, bidang="sektor", **extra) == {ids["asing"]}
    assert _cari(client, bidang="iknb", **extra) == set()
    assert _cari(client, bidang="Perbankan", **extra) == {ids["lain"]}


# ---------------------------------------------------------------------------
# Tes sinkron dengan pipeline (dibaca, tidak diimpor)
# ---------------------------------------------------------------------------
def _wajib_ada(path: Path) -> None:
    if not path.exists():
        pytest.skip(f"{path} tidak ditemukan (checkout tanpa folder pipeline/); tes sinkron dilewati")


def test_b13_sinkron_kategori_yaml():
    _wajib_ada(KATEGORI_YAML)
    yaml = pytest.importorskip("yaml", reason="PyYAML tidak tersedia; tes sinkron kategori.yaml dilewati")
    raw = yaml.safe_load(KATEGORI_YAML.read_text(encoding="utf-8"))
    dari_yaml = [(k["kode"], k["label"], tuple(k.get("sektor_jdih") or ())) for k in raw["kategori"]]
    assert KATEGORI_BIDANG == dari_yaml, "salin ulang kategori dari pipeline/config/kategori.yaml ke bidang_baku.py"
    assert raw["kategori_default"] not in KODE_BIDANG


def _ast_classify() -> ast.Module:
    _wajib_ada(CLASSIFY_PY)
    return ast.parse(CLASSIFY_PY.read_text(encoding="utf-8"))


def test_b14_sinkron_alias_bidang():
    for node in ast.walk(_ast_classify()):
        target = getattr(node, "target", None) or (getattr(node, "targets", None) or [None])[0]
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and getattr(target, "id", None) == "_ALIAS_BIDANG":
            assert ALIAS_BIDANG == ast.literal_eval(node.value), "salin ulang _ALIAS_BIDANG dari classify.py"
            return
    pytest.fail("_ALIAS_BIDANG tidak ditemukan di classify.py")


def _badan_fungsi(modul: ast.Module, nama: str) -> str:
    fn = next(n for n in modul.body if isinstance(n, ast.FunctionDef) and n.name == nama)
    badan = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    return ast.dump(ast.Module(body=badan, type_ignores=[]))


@pytest.mark.parametrize("nama", ["sektor_key", "_tanpa_tanda"])
def test_b15_sinkron_fungsi_kunci(nama):
    """Cara pembuatan kunci pencocokan harus sama persis dengan pipeline (docstring diabaikan)."""
    pipeline = _ast_classify()
    backend = ast.parse(Path(bidang_baku.__file__).read_text(encoding="utf-8"))
    assert _badan_fungsi(backend, nama) == _badan_fungsi(pipeline, nama)
