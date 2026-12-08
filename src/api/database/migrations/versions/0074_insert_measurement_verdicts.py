"""Insert the verdicts on the data of an alert.

Revision ID: 0074
Revises: 0073
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0074"
down_revision: str | None = "0073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO "R_VERDICT_MESURE" ("CD_VERDICT_MESURE", "LB_VERDICT_MESURE") VALUES
            ('ERROR', 'Erreur de mesure probable'),
            ('REAL', 'Comportement réel'),
            ('UNSURE', 'À confirmer')
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM "R_VERDICT_MESURE" WHERE "CD_VERDICT_MESURE" IN ('ERROR', 'REAL', 'UNSURE')
        """
    )
