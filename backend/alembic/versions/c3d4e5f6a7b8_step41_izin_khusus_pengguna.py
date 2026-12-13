"""step41 izin_khusus per pengguna

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column(
            'izin_khusus',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment='Daftar kode izin khusus akun; NULL = ikut bawaan peran',
        ),
    )


def downgrade() -> None:
    op.drop_column('users', 'izin_khusus')
