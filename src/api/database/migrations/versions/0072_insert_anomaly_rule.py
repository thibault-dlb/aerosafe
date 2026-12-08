"""Insert the rule IA, raised by the anomaly model (BF-15).

The Supervisor edits its threshold and disables it like any other rule (UC-05).

Revision ID: 0072
Revises: 0071
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0072"
down_revision: str | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO "REGLE" ("CD_REGLE", "LB_DESCRIPTION", "NB_SEUIL", "ID_UNITE", "ID_CRITICITE")
        SELECT 'IA', 'Comportement de vol inhabituel selon le modèle d''apprentissage automatique',
               99.9, u."ID", c."ID"
        FROM "R_UNITE" u, "R_CRITICITE" c
        WHERE u."CD_UNITE" = 'score' AND c."CD_CRITICITE" = 'MEDIUM'
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM \"REGLE\" WHERE \"CD_REGLE\" = 'IA'")
