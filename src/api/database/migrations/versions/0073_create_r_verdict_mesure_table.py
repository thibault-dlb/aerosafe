"""Create the R_VERDICT_MESURE table.

Revision ID: 0073
Revises: 0072
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE "R_VERDICT_MESURE" (
            "ID" BIGINT GENERATED ALWAYS AS IDENTITY,
            "CD_VERDICT_MESURE" TEXT NOT NULL,
            "LB_VERDICT_MESURE" TEXT NOT NULL,
            is_active BOOLEAN DEFAULT true NOT NULL,
            CONSTRAINT pk_r_verdict_mesure PRIMARY KEY ("ID"),
            CONSTRAINT uq_r_verdict_mesure_cd_verdict_mesure UNIQUE ("CD_VERDICT_MESURE")
        )
        """
    )
    op.execute("COMMENT ON TABLE \"R_VERDICT_MESURE\" IS 'Référentiel des avis sur les données d''une alerte : erreur de mesure, comportement réel ou à confirmer.'")
    op.execute("COMMENT ON COLUMN \"R_VERDICT_MESURE\".\"ID\" IS 'Identifiant technique du verdict.'")
    op.execute("COMMENT ON COLUMN \"R_VERDICT_MESURE\".\"CD_VERDICT_MESURE\" IS 'Code stable du verdict.'")
    op.execute("COMMENT ON COLUMN \"R_VERDICT_MESURE\".\"LB_VERDICT_MESURE\" IS 'Libellé du verdict affiché à l''écran.'")
    op.execute("COMMENT ON COLUMN \"R_VERDICT_MESURE\".is_active IS 'Indique si le verdict peut encore être utilisé.'")


def downgrade() -> None:
    op.execute('DROP TABLE "R_VERDICT_MESURE"')
