"""Profiles: whether the person is ready to study or work in another city.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # NULL for everyone who answered the questionnaire before the question was asked.
    op.add_column("profiles", sa.Column("ready_to_relocate", sa.Boolean(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("profiles", "ready_to_relocate")
