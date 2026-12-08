"""Add the verdict on the data to ALERTE.

An alert raised by a value that no aircraft produced stays an alert: the verdict only says how
much the data behind it can be trusted.

Revision ID: 0075
Revises: 0074
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE "ALERTE"
            ADD COLUMN "ID_VERDICT_MESURE" BIGINT,
            ADD COLUMN "NB_PROBABILITE_ERREUR" NUMERIC(4, 3),
            ADD COLUMN "DT_VERDICT" TIMESTAMP WITH TIME ZONE,
            ADD CONSTRAINT fk_alerte_id_verdict_mesure FOREIGN KEY ("ID_VERDICT_MESURE")
                REFERENCES "R_VERDICT_MESURE" ("ID") ON DELETE RESTRICT,
            ADD CONSTRAINT ck_alerte_verdict_complete CHECK (
                ("ID_VERDICT_MESURE" IS NULL) = ("DT_VERDICT" IS NULL)
                AND ("ID_VERDICT_MESURE" IS NULL) = ("NB_PROBABILITE_ERREUR" IS NULL)
            ),
            ADD CONSTRAINT ck_alerte_error_probability CHECK (
                "NB_PROBABILITE_ERREUR" BETWEEN 0 AND 1
            )
        """
    )
    op.execute('CREATE INDEX idx_alerte_verdict_mesure ON "ALERTE" ("ID_VERDICT_MESURE")')
    op.execute("COMMENT ON COLUMN \"ALERTE\".\"ID_VERDICT_MESURE\" IS 'Avis sur les données qui ont déclenché l''alerte ; NULL si aucun.'")
    op.execute("COMMENT ON COLUMN \"ALERTE\".\"NB_PROBABILITE_ERREUR\" IS 'Probabilité, de 0 à 1, que l''alerte vienne d''une erreur de mesure.'")
    op.execute("COMMENT ON COLUMN \"ALERTE\".\"DT_VERDICT\" IS 'Instant du dernier calcul du verdict ; recalculé une fois les relevés suivants reçus.'")


def downgrade() -> None:
    op.execute('DROP INDEX idx_alerte_verdict_mesure')
    op.execute(
        """
        ALTER TABLE "ALERTE"
            DROP CONSTRAINT ck_alerte_error_probability,
            DROP CONSTRAINT ck_alerte_verdict_complete,
            DROP CONSTRAINT fk_alerte_id_verdict_mesure,
            DROP COLUMN "DT_VERDICT",
            DROP COLUMN "NB_PROBABILITE_ERREUR",
            DROP COLUMN "ID_VERDICT_MESURE"
        """
    )
