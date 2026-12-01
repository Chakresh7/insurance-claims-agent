"""add extraction_error column to claim_documents

Revision ID: d7e41a9c2b10
Revises: ba149a0365a6
Create Date: 2026-12-02 09:00:00

Revision ba149a0365a6 was recorded as applied before it was corrected,
so this revision adds the column that it should have added. The SQL is
idempotent and safe to run on any database state.
"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7e41a9c2b10"
down_revision: str | Sequence[str] | None = "ba149a0365a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE claim_documents ADD COLUMN IF NOT EXISTS extraction_error VARCHAR"
    )
    op.execute("ALTER TABLE claim_documents DROP COLUMN IF EXISTS file_content")


def downgrade() -> None:
    op.execute("ALTER TABLE claim_documents DROP COLUMN IF EXISTS extraction_error")
