"""step40 draft_tanggapan_versi

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'draft_tanggapan_versi',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=False, comment='ID draft kajian yang ditanggapi'),
        sa.Column('profil', sa.String(length=64), nullable=False, comment='ID profil PoV unit (mis. unit_bisnis_it)'),
        sa.Column('nomor_versi', sa.Integer(), nullable=False, comment='Nomor versi berurutan mulai 1 per (document_id, profil)'),
        sa.Column('sudah', postgresql.JSONB(astext_type=sa.Text()), nullable=False, comment='Tanggapan analis per pasal: {nama pasal: teks}'),
        sa.Column('catatan_versi', sa.String(length=500), nullable=True, comment='Keterangan singkat versi dari analis (opsional)'),
        sa.Column('dibuat_oleh', sa.Integer(), nullable=True, comment='ID user yang menyimpan versi (null bila auth mati)'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Waktu versi disimpan'),
        sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['dibuat_oleh'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id', 'profil', 'nomor_versi', name='uq_draft_tanggapan_versi_doc_profil_nomor'),
    )
    op.create_index('ix_draft_tanggapan_versi_id', 'draft_tanggapan_versi', ['id'], unique=False)
    op.create_index('ix_draft_tanggapan_versi_document_id', 'draft_tanggapan_versi', ['document_id'], unique=False)
    op.create_index('ix_draft_tanggapan_versi_doc_profil', 'draft_tanggapan_versi', ['document_id', 'profil'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_draft_tanggapan_versi_doc_profil', table_name='draft_tanggapan_versi')
    op.drop_index('ix_draft_tanggapan_versi_document_id', table_name='draft_tanggapan_versi')
    op.drop_index('ix_draft_tanggapan_versi_id', table_name='draft_tanggapan_versi')
    op.drop_table('draft_tanggapan_versi')
