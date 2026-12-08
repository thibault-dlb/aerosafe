"""Create the MODELE_DETECTION table.

One row per trained anomaly model that has scored traffic, so every score says which model gave it.

Revision ID: 0067
Revises: 0066
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE "MODELE_DETECTION" (
            "ID" BIGINT GENERATED ALWAYS AS IDENTITY,
            "CD_ULID" TEXT NOT NULL,
            "CD_VERSION" TEXT NOT NULL,
            "LB_ALGORITHME" TEXT NOT NULL,
            "DT_DEBUT_DONNEES" TIMESTAMP WITH TIME ZONE NOT NULL,
            "DT_FIN_DONNEES" TIMESTAMP WITH TIME ZONE NOT NULL,
            "NB_FENETRES" BIGINT NOT NULL,
            "LB_EMPREINTE" TEXT NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            deleted_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT pk_modele_detection PRIMARY KEY ("ID"),
            CONSTRAINT ck_modele_detection_ulid_format CHECK ("CD_ULID" ~ '^[0-9A-HJKMNP-TV-Z]{26}$'),
            CONSTRAINT ck_modele_detection_windows_positive CHECK ("NB_FENETRES" > 0),
            CONSTRAINT ck_modele_detection_period_ordered CHECK ("DT_FIN_DONNEES" >= "DT_DEBUT_DONNEES"),
            CONSTRAINT uq_modele_detection_cd_ulid UNIQUE ("CD_ULID"),
            CONSTRAINT uq_modele_detection_cd_version UNIQUE ("CD_VERSION")
        )
        """
    )
    op.execute("CREATE TRIGGER trg_modele_detection_updated_at BEFORE UPDATE ON \"MODELE_DETECTION\" FOR EACH ROW EXECUTE FUNCTION set_updated_at()")
    op.execute("COMMENT ON TABLE \"MODELE_DETECTION\" IS 'Modèle d''apprentissage automatique de détection d''anomalies ayant noté du trafic.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"ID\" IS 'Identifiant technique du modèle.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"CD_ULID\" IS 'Identifiant ULID exposé par l''API, généré par l''application.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"CD_VERSION\" IS 'Version du modèle, inscrite dans son fichier (clé métier).'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"LB_ALGORITHME\" IS 'Algorithme d''apprentissage utilisé.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"DT_DEBUT_DONNEES\" IS 'Début de la période des données d''apprentissage.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"DT_FIN_DONNEES\" IS 'Fin de la période des données d''apprentissage.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"NB_FENETRES\" IS 'Nombre de fenêtres de vol utilisées pour l''apprentissage.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".\"LB_EMPREINTE\" IS 'Empreinte SHA-256 du fichier du modèle.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".created_at IS 'Date de création de la ligne.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".updated_at IS 'Date de dernière modification de la ligne.'")
    op.execute("COMMENT ON COLUMN \"MODELE_DETECTION\".deleted_at IS 'Date de suppression logique ; NULL si la ligne est active.'")


def downgrade() -> None:
    op.execute("DROP TABLE \"MODELE_DETECTION\"")
