"""
tests/test_kategori_tanpa_lampiran.py
Lanjutan #292: jumlah dokumen AKTIF per kategori (pohon, detail, respons PATCH) tidak menghitung lampiran
(is_attachment), sama seperti dashboard. Hitungan nonaktif dan pengaman hapus kategori tetap menghitung semua
dokumen, termasuk lampiran. Semua data rekaan.
"""
import uuid
from typing import Any, Dict, List, Optional

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.document import Document
from app.models.enums import KlasifikasiAkses, PeranDokumen, StatusKeberlakuan, StatusPemrosesan
from app.services.category_service import CategoryService


def _dok(db: Session, category_id: int, **kw) -> Document:
    rnd = uuid.uuid4().hex[:10]
    data = dict(
        title=f"Dokumen Rekaan Kategori {rnd}",
        regulation_number=f"{rnd}/POJK.01/2024",
        regulation_type="POJK",
        regulation_year=2024,
        file_path_pdf=f"kb/Rekaan/{rnd}.pdf",
        file_hash=f"hash_kat_lampiran_{rnd}",
        file_size_bytes=100,
        access_classification=KlasifikasiAkses.publik,
        document_role=PeranDokumen.corpus_eksisting,
        status_keberlakuan=StatusKeberlakuan.berlaku,
        processing_status=StatusPemrosesan.terindeks,
        category_id=category_id,
        is_active=True,
    )
    data.update(kw)
    doc = Document(**data)
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def _lampiran(db: Session, category_id: int, induk: Document, label: str, **kw) -> Document:
    return _dok(db, category_id, title=f"{label} {induk.title}", is_attachment=True,
                parent_document_id=induk.id, attachment_label=label, **kw)


def _cari(nodes: List[Dict[str, Any]], cat_id: int) -> Optional[Dict[str, Any]]:
    for n in nodes:
        if n["id"] == cat_id:
            return n
        hit = _cari(n.get("children") or [], cat_id)
        if hit:
            return hit
    return None


def _siapkan(db: Session):
    svc = CategoryService(db)
    induk = svc.create(f"Induk Rekaan Lampiran {uuid.uuid4().hex[:6]}")
    sub = svc.create("Sub Rekaan Lampiran", parent_id=induk.id)
    utama_sub = _dok(db, sub.id, title="POJK Rekaan Utama Sub")
    _lampiran(db, sub.id, utama_sub, "Abstrak")
    _lampiran(db, sub.id, utama_sub, "FAQ")
    _lampiran(db, sub.id, utama_sub, "Lampiran I", is_active=False, deactivated_reason="Rekaan menunggu pemulihan")
    _dok(db, induk.id, title="POJK Rekaan Utama Induk")
    return induk, sub


# ---------------------------------------------------------------------------
# Pohon kategori (GET /categories/tree dan CategoryService.tree)
# ---------------------------------------------------------------------------
def test_pohon_kategori_tidak_menghitung_lampiran_aktif(client: TestClient, db_session: Session):
    induk, sub = _siapkan(db_session)

    resp = client.get("/api/v1/categories/tree")
    assert resp.status_code == 200, resp.text
    pohon = resp.json()

    n_sub = _cari(pohon, sub.id)
    assert n_sub is not None
    assert n_sub["document_count"] == 1
    assert n_sub["jumlah_dokumen"] == 1
    assert n_sub["total_document_count"] == 1
    assert n_sub["jumlah_dokumen_nonaktif"] == 1  # lampiran nonaktif tetap terlihat

    n_induk = _cari(pohon, induk.id)
    assert n_induk["document_count"] == 1
    assert n_induk["jumlah_dokumen"] == 1
    assert n_induk["total_document_count"] == 2
    assert n_induk["jumlah_dokumen_nonaktif"] == 0

    # Layanan langsung memberi angka yang sama
    n_svc = _cari(CategoryService(db_session).tree(), sub.id)
    assert (n_svc["document_count"], n_svc["total_document_count"], n_svc["jumlah_dokumen_nonaktif"]) == (1, 1, 1)


# ---------------------------------------------------------------------------
# Detail (GET /categories/{id}) dan respons PATCH
# ---------------------------------------------------------------------------
def test_detail_kategori_tidak_menghitung_lampiran_aktif(client: TestClient, db_session: Session):
    _, sub = _siapkan(db_session)

    resp = client.get(f"/api/v1/categories/{sub.id}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["document_count"] == 1
    assert body["jumlah_dokumen"] == 1
    assert body["jumlah_dokumen_nonaktif"] == 1


def test_respons_patch_kategori_tidak_menghitung_lampiran_aktif(client: TestClient, db_session: Session):
    _, sub = _siapkan(db_session)

    # Ubah aturan klasifikasi saja: tidak ada relokasi berkas
    resp = client.patch(f"/api/v1/categories/{sub.id}", json={"classification_rule": '{"keywords": ["rekaan"]}'})
    assert resp.status_code == 200, resp.text
    kategori = resp.json()["kategori"]
    assert kategori["document_count"] == 1
    assert kategori["jumlah_dokumen"] == 1
    assert kategori["jumlah_dokumen_nonaktif"] == 1


# ---------------------------------------------------------------------------
# Pengaman hapus: lampiran tetap dokumen yang terikat ke kategori
# ---------------------------------------------------------------------------
def test_hapus_kategori_berisi_lampiran_aktif_saja_tetap_409(client: TestClient, db_session: Session):
    svc = CategoryService(db_session)
    kat_induk_lain = svc.create(f"Kategori Induk Lain Rekaan {uuid.uuid4().hex[:6]}")
    kat_lampiran = svc.create(f"Kategori Hanya Lampiran Rekaan {uuid.uuid4().hex[:6]}")
    induk = _dok(db_session, kat_induk_lain.id, title="POJK Rekaan Induk Lain")
    _lampiran(db_session, kat_lampiran.id, induk, "Abstrak")

    # Tampilan: kategori terlihat kosong (lampiran bukan regulasi tersendiri)
    detail = client.get(f"/api/v1/categories/{kat_lampiran.id}").json()
    assert detail["document_count"] == 0

    # Pengaman: tetap ditolak karena masih ada dokumen (lampiran aktif)
    resp = client.delete(f"/api/v1/categories/{kat_lampiran.id}")
    assert resp.status_code == 409, resp.text
    detail_409 = resp.json()["detail"]
    assert detail_409["dokumen_aktif"] == 1
    assert detail_409["dokumen_nonaktif"] == 0
    assert detail_409["dokumen"] == 1
    db_session.expire_all()
    assert db_session.query(Category).filter(Category.id == kat_lampiran.id).first() is not None
