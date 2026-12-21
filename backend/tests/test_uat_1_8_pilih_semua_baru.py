"""
UAT Fase 1 No 1.8: "Pilih Semua Baru" hanya mencentang kandidat berstatus Baru.

Di staging, kandidat "Mungkin Ada" (mis. POJK 20/2026 Perubahan Kedua) ikut tercentang karena
select_all_new menyaring "bukan sudah_ada". Kini select_all_new = match_status 'baru' + doc_kind utama,
selaras dengan pencentangan awal (_compare_candidates_with_kb). Aksi 'set' tetap boleh mencentang
'mungkin_ada' secara manual; 'sudah_ada' tetap ditolak. Data rekaan, tanpa jaringan.
"""
import hashlib

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import StatusKandidat, StatusPindai
from app.models.scan_candidate import ScanCandidate
from app.models.scan_session import ScanSession

BARIS = [
    # (nama berkas, match_status, doc_kind)
    ("pojk-20-2026.pdf", StatusKandidat.baru, "utama"),
    ("pojk-21-2026.pdf", StatusKandidat.baru, None),  # doc_kind kosong = utama
    ("abstrak-pojk-20-2026.pdf", StatusKandidat.baru, "abstrak"),
    ("pojk-20-2026-perubahan-kedua.pdf", StatusKandidat.mungkin_ada, "utama"),
    ("pojk-11-2022.pdf", StatusKandidat.sudah_ada, "utama"),
]


def _sesi_campuran(db: Session) -> ScanSession:
    sesi = ScanSession(start_url="https://ojk.go.id/rekaan-1-8", status=StatusPindai.siap_dipilih,
                       candidates_total=5, candidates_new=3, candidates_uncertain=1, candidates_existing=1)
    db.add(sesi)
    db.flush()
    for fn, status, kind in BARIS:
        url = f"https://ojk.go.id/rekaan-1-8/{fn}"
        db.add(ScanCandidate(scan_id=sesi.id, url=url, url_hash=hashlib.sha256(url.encode()).hexdigest(),
                             filename=fn, doc_kind=kind, match_status=status, selected=False))
    db.commit()
    return sesi


def _kandidat(client: TestClient, scan_id: int) -> dict:
    r = client.get(f"/api/v1/scans/{scan_id}/candidates?limit=200")
    assert r.status_code == 200, r.text
    return {c["filename"]: c for c in r.json()["items"]}


def _pilih(client: TestClient, scan_id: int, **body) -> dict:
    r = client.patch(f"/api/v1/scans/{scan_id}/selection", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_uat18_select_all_new_hanya_baru_utama(client: TestClient, db_session: Session):
    sesi = _sesi_campuran(db_session)

    hasil = _pilih(client, sesi.id, action="select_all_new")

    terpilih = {fn for fn, c in _kandidat(client, sesi.id).items() if c["selected"]}
    assert terpilih == {"pojk-20-2026.pdf", "pojk-21-2026.pdf"}
    assert hasil["summary"]["terpilih"] == 2
    assert hasil["summary"]["mungkin_ada"] == 1
    assert hasil["rejected_ids"] == []


def test_uat18_select_all_new_mencabut_mungkin_ada_yang_tercentang(client: TestClient, db_session: Session):
    """Aksi ini menetapkan ulang seluruh centang: mungkin_ada yang sebelumnya tercentang menjadi tidak."""
    sesi = _sesi_campuran(db_session)
    kand = _kandidat(client, sesi.id)
    _pilih(client, sesi.id, action="set", candidate_ids=[kand["pojk-20-2026-perubahan-kedua.pdf"]["id"]],
           selected=True)

    hasil = _pilih(client, sesi.id, action="select_all_new")

    assert _kandidat(client, sesi.id)["pojk-20-2026-perubahan-kedua.pdf"]["selected"] is False
    assert hasil["summary"]["terpilih"] == 2


def test_uat18_set_tetap_bisa_mencentang_mungkin_ada(client: TestClient, db_session: Session):
    sesi = _sesi_campuran(db_session)
    _pilih(client, sesi.id, action="select_all_new")
    kand = _kandidat(client, sesi.id)
    id_mungkin = kand["pojk-20-2026-perubahan-kedua.pdf"]["id"]
    id_sudah = kand["pojk-11-2022.pdf"]["id"]

    hasil = _pilih(client, sesi.id, action="set", candidate_ids=[id_mungkin, id_sudah], selected=True)

    kand = _kandidat(client, sesi.id)
    assert kand["pojk-20-2026-perubahan-kedua.pdf"]["selected"] is True
    assert kand["pojk-11-2022.pdf"]["selected"] is False
    assert [r["id"] for r in hasil["rejected_ids"]] == [id_sudah]
    assert hasil["summary"]["terpilih"] == 3
