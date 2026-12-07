"""Insert the unit of the threshold of the anomaly rule.

Revision ID: 0071
Revises: 0070
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("INSERT INTO \"R_UNITE\" (\"CD_UNITE\", \"LB_UNITE\") VALUES ('score', 'score d''anomalie de 0 à 100')")


def downgrade() -> None:
    op.execute("DELETE FROM \"R_UNITE\" WHERE \"CD_UNITE\" = 'score'")
