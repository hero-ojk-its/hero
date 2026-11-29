"""
app/models/draft_tanggapan_versi.py
Model SQLAlchemy: DraftTanggapanVersi
[US-56, Issue #80] Riwayat versi draft tanggapan PoV (opsi A: tanggapan analis per pasal, `sudah`).
"""
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base


class DraftTanggapanVersi(Base):
    """
    Tabel: draft_tanggapan_versi
    Satu baris = satu versi tanggapan analis per pasal (`sudah`) untuk satu draft kajian dan satu profil PoV.
    Nomor versi berurutan mulai 1 per (document_id, profil). Riwayat bersifat tambah-saja:
    versi tidak pernah diubah atau dihapus lewat API (ikut terhapus bila dokumennya dihapus).
    """

    __tablename__ = "draft_tanggapan_versi"
    __table_args__ = (
        UniqueConstraint("document_id", "profil", "nomor_versi", name="uq_draft_tanggapan_versi_doc_profil_nomor"),
        Index("ix_draft_tanggapan_versi_doc_profil", "document_id", "profil"),
    )

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(
        Integer,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="ID draft kajian yang ditanggapi",
    )
    profil = Column(
        String(64),
        nullable=False,
        comment="ID profil PoV unit (mis. unit_bisnis_it)",
    )
    nomor_versi = Column(
        Integer,
        nullable=False,
        comment="Nomor versi berurutan mulai 1 per (document_id, profil)",
    )
    sudah = Column(
        JSONB,
        nullable=False,
        comment="Tanggapan analis per pasal: {nama pasal: teks}",
    )
    catatan_versi = Column(
        String(500),
        nullable=True,
        comment="Keterangan singkat versi dari analis (opsional)",
    )
    dibuat_oleh = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="ID user yang menyimpan versi (null bila auth mati)",
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Waktu versi disimpan",
    )

    document = relationship("Document")
    pembuat = relationship("User")
