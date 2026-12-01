"""Drop the default of AERONEF.ID_SOURCE_DONNEE: the source of an aircraft is always given.

The column was added with `DEFAULT 1` (the source DIRECT, OpenSky) so that the rows written
before adsb.fi existed became OpenSky ones. That default has done its work, and it is a trap
since there are three sources: an insert that forgets the source silently stores an OpenSky
aircraft. Every writer of the table now gives the source (the collection, the historical
import and the tests), so a missing one fails on the NOT NULL instead. The comment of the
column no longer calls DIRECT the default. Dropping a default is a catalogue change: no row is
rewritten and the lock is brief.

Revision ID: 0064
Revises: 0063
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('ALTER TABLE "AERONEF" ALTER COLUMN "ID_SOURCE_DONNEE" DROP DEFAULT')
    op.execute(
        'COMMENT ON COLUMN "AERONEF"."ID_SOURCE_DONNEE" IS '
        "'Source de l''aéronef : collecte OpenSky en direct (DIRECT), collecte adsb.fi en direct (ADSBFI) ou trafic historique rejoué (REJEU) ; toujours donnée à l''insertion.'"
    )


def downgrade() -> None:
    op.execute('ALTER TABLE "AERONEF" ALTER COLUMN "ID_SOURCE_DONNEE" SET DEFAULT 1')
    op.execute(
        'COMMENT ON COLUMN "AERONEF"."ID_SOURCE_DONNEE" IS '
        "'Source de l''aéronef : collecte OpenSky en direct (DIRECT, par défaut), collecte adsb.fi en direct (ADSBFI) ou trafic historique rejoué (REJEU).'"
    )
