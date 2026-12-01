"""document extraction error; drop file_content

Revision ID: ba149a0365a6
Revises: b2ca18b6ee44
Create Date: 2026-12-01 12:35:33.433503

PDFs now live in Neon Object Storage, so the file_content column is no
longer used. The SQL is idempotent: it works whether or not the earlier
file_content migration was already applied.
"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ba149a0365a6"
down_revision: str | Sequence[str] | None = "b2ca18b6ee44"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE claim_documents DROP COLUMN IF EXISTS file_content")
    op.execute(
        "ALTER TABLE claim_documents ADD COLUMN IF NOT EXISTS extraction_error VARCHAR"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE claim_documents DROP COLUMN IF EXISTS extraction_error")
    op.execute(
        "ALTER TABLE claim_documents ADD COLUMN IF NOT EXISTS file_content BYTEA"
    )
