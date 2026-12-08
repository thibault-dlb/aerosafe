"""Insert the factors of an anomaly score.

Revision ID: 0069
Revises: 0068
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO "R_FACTEUR_ANOMALIE" ("CD_FACTEUR_ANOMALIE", "LB_FACTEUR_ANOMALIE") VALUES
            ('VERTICAL', 'Variation d''altitude'),
            ('SPEED', 'Variation de vitesse'),
            ('HEADING', 'Variation de cap'),
            ('PROFILE', 'Combinaison inhabituelle')
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM \"R_FACTEUR_ANOMALIE\" WHERE \"CD_FACTEUR_ANOMALIE\" IN ('VERTICAL', 'SPEED', 'HEADING', 'PROFILE')")
