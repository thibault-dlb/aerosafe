"""Create the R_FACTEUR_ANOMALIE table.

Revision ID: 0068
Revises: 0067
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0068"
down_revision: str | None = "0067"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE "R_FACTEUR_ANOMALIE" (
            "ID" BIGINT GENERATED ALWAYS AS IDENTITY,
            "CD_FACTEUR_ANOMALIE" TEXT NOT NULL,
            "LB_FACTEUR_ANOMALIE" TEXT NOT NULL,
            is_active BOOLEAN DEFAULT true NOT NULL,
            CONSTRAINT pk_r_facteur_anomalie PRIMARY KEY ("ID"),
            CONSTRAINT uq_r_facteur_anomalie_cd_facteur_anomalie UNIQUE ("CD_FACTEUR_ANOMALIE")
        )
        """
    )
    op.execute("COMMENT ON TABLE \"R_FACTEUR_ANOMALIE\" IS 'Référentiel des grandeurs qui expliquent le plus un score d''anomalie.'")
    op.execute("COMMENT ON COLUMN \"R_FACTEUR_ANOMALIE\".\"ID\" IS 'Identifiant technique du facteur.'")
    op.execute("COMMENT ON COLUMN \"R_FACTEUR_ANOMALIE\".\"CD_FACTEUR_ANOMALIE\" IS 'Code stable du facteur.'")
    op.execute("COMMENT ON COLUMN \"R_FACTEUR_ANOMALIE\".\"LB_FACTEUR_ANOMALIE\" IS 'Libellé du facteur affiché à l''écran.'")
    op.execute("COMMENT ON COLUMN \"R_FACTEUR_ANOMALIE\".is_active IS 'Indique si le facteur peut encore être utilisé.'")


def downgrade() -> None:
    op.execute("DROP TABLE \"R_FACTEUR_ANOMALIE\"")
