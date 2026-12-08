"""Create the SCORE_ANOMALIE table.

A score refers to a flight and to an instant, never to a row of OBSERVATION: the observations of
adsb.fi are deleted after a week.

Revision ID: 0070
Revises: 0069
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE "SCORE_ANOMALIE" (
            "ID" BIGINT GENERATED ALWAYS AS IDENTITY,
            "ID_AERONEF" BIGINT NOT NULL,
            "ID_VOL" BIGINT NOT NULL,
            "ID_MODELE_DETECTION" BIGINT NOT NULL,
            "ID_FACTEUR_ANOMALIE" BIGINT NOT NULL,
            "DT_CALCUL" TIMESTAMP WITH TIME ZONE NOT NULL,
            "NB_SCORE" NUMERIC(6, 3) NOT NULL,
            "NB_ERREUR" NUMERIC(14, 6) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            deleted_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT pk_score_anomalie PRIMARY KEY ("ID"),
            CONSTRAINT ck_score_anomalie_score_range CHECK ("NB_SCORE" BETWEEN 0 AND 100),
            CONSTRAINT fk_score_anomalie_id_aeronef FOREIGN KEY("ID_AERONEF") REFERENCES "AERONEF" ("ID") ON DELETE RESTRICT,
            CONSTRAINT fk_score_anomalie_id_vol_id_aeronef FOREIGN KEY("ID_VOL", "ID_AERONEF") REFERENCES "VOL" ("ID", "ID_AERONEF") ON DELETE RESTRICT,
            CONSTRAINT fk_score_anomalie_id_modele_detection FOREIGN KEY("ID_MODELE_DETECTION") REFERENCES "MODELE_DETECTION" ("ID") ON DELETE RESTRICT,
            CONSTRAINT fk_score_anomalie_id_facteur_anomalie FOREIGN KEY("ID_FACTEUR_ANOMALIE") REFERENCES "R_FACTEUR_ANOMALIE" ("ID") ON DELETE RESTRICT
        )
        """
    )
    op.execute("CREATE INDEX idx_score_anomalie_aeronef ON \"SCORE_ANOMALIE\" (\"ID_AERONEF\")")
    op.execute("CREATE INDEX idx_score_anomalie_vol ON \"SCORE_ANOMALIE\" (\"ID_VOL\", \"DT_CALCUL\")")
    op.execute("CREATE INDEX idx_score_anomalie_modele ON \"SCORE_ANOMALIE\" (\"ID_MODELE_DETECTION\")")
    op.execute("CREATE INDEX idx_score_anomalie_facteur ON \"SCORE_ANOMALIE\" (\"ID_FACTEUR_ANOMALIE\")")
    op.execute("CREATE INDEX idx_score_anomalie_calcul ON \"SCORE_ANOMALIE\" (\"DT_CALCUL\")")
    op.execute("CREATE UNIQUE INDEX uq_score_anomalie_aeronef_calcul ON \"SCORE_ANOMALIE\" (\"ID_AERONEF\", \"DT_CALCUL\") WHERE deleted_at IS NULL")
    op.execute("CREATE TRIGGER trg_score_anomalie_updated_at BEFORE UPDATE ON \"SCORE_ANOMALIE\" FOR EACH ROW EXECUTE FUNCTION set_updated_at()")
    op.execute("COMMENT ON TABLE \"SCORE_ANOMALIE\" IS 'Score d''anomalie donné par le modèle aux dernières minutes d''un vol.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"ID\" IS 'Identifiant technique du score.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"ID_AERONEF\" IS 'Aéronef noté.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"ID_VOL\" IS 'Vol noté, de cet aéronef.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"ID_MODELE_DETECTION\" IS 'Modèle qui a donné le score.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"ID_FACTEUR_ANOMALIE\" IS 'Grandeur qui explique le plus le score.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"DT_CALCUL\" IS 'Instant du dernier relevé de la fenêtre notée.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"NB_SCORE\" IS 'Score de 0 à 100 : part des situations normales moins inhabituelles que celle-ci.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".\"NB_ERREUR\" IS 'Erreur de reconstruction du modèle, valeur brute dont le score est tiré.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".created_at IS 'Date de création de la ligne.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".updated_at IS 'Date de dernière modification de la ligne.'")
    op.execute("COMMENT ON COLUMN \"SCORE_ANOMALIE\".deleted_at IS 'Date de suppression logique ; NULL si la ligne est active.'")


def downgrade() -> None:
    op.execute("DROP TABLE \"SCORE_ANOMALIE\"")
