from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.models import (
    ULID_PATTERN,
    Base,
    PublicIdMixin,
    TimestampMixin,
    primary_key,
    table_args,
)


class DetectionModel(PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "MODELE_DETECTION"
    __table_args__ = table_args(
        CheckConstraint(f"\"CD_ULID\" ~ '{ULID_PATTERN}'", name="ulid_format"),
        CheckConstraint('"NB_FENETRES" > 0', name="windows_positive"),
        CheckConstraint('"DT_FIN_DONNEES" >= "DT_DEBUT_DONNEES"', name="period_ordered"),
        comment="Modèle d'apprentissage automatique de détection d'anomalies ayant noté du trafic.",
    )

    id: Mapped[int] = primary_key("Identifiant technique du modèle.")
    version: Mapped[str] = mapped_column(
        "CD_VERSION",
        Text,
        nullable=False,
        unique=True,
        comment="Version du modèle, inscrite dans son fichier (clé métier).",
    )
    algorithm: Mapped[str] = mapped_column(
        "LB_ALGORITHME", Text, nullable=False, comment="Algorithme d'apprentissage utilisé."
    )
    data_from: Mapped[datetime] = mapped_column(
        "DT_DEBUT_DONNEES",
        DateTime(timezone=True),
        nullable=False,
        comment="Début de la période des données d'apprentissage.",
    )
    data_to: Mapped[datetime] = mapped_column(
        "DT_FIN_DONNEES",
        DateTime(timezone=True),
        nullable=False,
        comment="Fin de la période des données d'apprentissage.",
    )
    windows: Mapped[int] = mapped_column(
        "NB_FENETRES",
        BigInteger,
        nullable=False,
        comment="Nombre de fenêtres de vol utilisées pour l'apprentissage.",
    )
    checksum: Mapped[str] = mapped_column(
        "LB_EMPREINTE", Text, nullable=False, comment="Empreinte SHA-256 du fichier du modèle."
    )


class AnomalyFactor(Base):
    __tablename__ = "R_FACTEUR_ANOMALIE"
    __table_args__ = table_args(
        comment="Référentiel des grandeurs qui expliquent le plus un score d'anomalie."
    )

    id: Mapped[int] = primary_key("Identifiant technique du facteur.")
    code: Mapped[str] = mapped_column(
        "CD_FACTEUR_ANOMALIE",
        Text,
        nullable=False,
        unique=True,
        comment="Code stable du facteur.",
    )
    label: Mapped[str] = mapped_column(
        "LB_FACTEUR_ANOMALIE",
        Text,
        nullable=False,
        comment="Libellé du facteur affiché à l'écran.",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
        comment="Indique si le facteur peut encore être utilisé.",
    )


class MeasurementVerdict(Base):
    __tablename__ = "R_VERDICT_MESURE"
    __table_args__ = table_args(
        comment=(
            "Référentiel des avis sur les données d'une alerte : erreur de mesure, "
            "comportement réel ou à confirmer."
        )
    )

    id: Mapped[int] = primary_key("Identifiant technique du verdict.")
    code: Mapped[str] = mapped_column(
        "CD_VERDICT_MESURE",
        Text,
        nullable=False,
        unique=True,
        comment="Code stable du verdict.",
    )
    label: Mapped[str] = mapped_column(
        "LB_VERDICT_MESURE",
        Text,
        nullable=False,
        comment="Libellé du verdict affiché à l'écran.",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
        comment="Indique si le verdict peut encore être utilisé.",
    )


class AnomalyScore(TimestampMixin, Base):
    """The score the model gave to the last minutes of a flight."""

    __tablename__ = "SCORE_ANOMALIE"
    __table_args__ = table_args(
        CheckConstraint('"NB_SCORE" BETWEEN 0 AND 100', name="score_range"),
        ForeignKeyConstraint(
            ["ID_VOL", "ID_AERONEF"],
            ["VOL.ID", "VOL.ID_AERONEF"],
            ondelete="RESTRICT",
        ),
        Index("idx_score_anomalie_aeronef", "ID_AERONEF"),
        Index("idx_score_anomalie_vol", "ID_VOL", "DT_CALCUL"),
        Index("idx_score_anomalie_modele", "ID_MODELE_DETECTION"),
        Index("idx_score_anomalie_facteur", "ID_FACTEUR_ANOMALIE"),
        Index("idx_score_anomalie_calcul", "DT_CALCUL"),
        Index(
            "uq_score_anomalie_aeronef_calcul",
            "ID_AERONEF",
            "DT_CALCUL",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        comment="Score d'anomalie donné par le modèle aux dernières minutes d'un vol.",
    )

    id: Mapped[int] = primary_key("Identifiant technique du score.")
    aircraft_id: Mapped[int] = mapped_column(
        "ID_AERONEF",
        BigInteger,
        ForeignKey("AERONEF.ID", ondelete="RESTRICT"),
        nullable=False,
        comment="Aéronef noté.",
    )
    flight_id: Mapped[int] = mapped_column(
        "ID_VOL", BigInteger, nullable=False, comment="Vol noté, de cet aéronef."
    )
    model_id: Mapped[int] = mapped_column(
        "ID_MODELE_DETECTION",
        BigInteger,
        ForeignKey("MODELE_DETECTION.ID", ondelete="RESTRICT"),
        nullable=False,
        comment="Modèle qui a donné le score.",
    )
    factor_id: Mapped[int] = mapped_column(
        "ID_FACTEUR_ANOMALIE",
        BigInteger,
        ForeignKey("R_FACTEUR_ANOMALIE.ID", ondelete="RESTRICT"),
        nullable=False,
        comment="Grandeur qui explique le plus le score.",
    )
    scored_at: Mapped[datetime] = mapped_column(
        "DT_CALCUL",
        DateTime(timezone=True),
        nullable=False,
        comment="Instant du dernier relevé de la fenêtre notée.",
    )
    score: Mapped[Decimal] = mapped_column(
        "NB_SCORE",
        Numeric(6, 3),
        nullable=False,
        comment="Score de 0 à 100 : part des situations normales moins inhabituelles que celle-ci.",
    )
    error: Mapped[Decimal] = mapped_column(
        "NB_ERREUR",
        Numeric(14, 6),
        nullable=False,
        comment="Erreur de reconstruction du modèle, valeur brute dont le score est tiré.",
    )
