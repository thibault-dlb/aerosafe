"""Make the default administrator choose a password at the first sign-in.

Migration 0046 created admin@aerosafe.com with the published password `admin`, and left it to
whoever installs the application to change it. Nothing made them: a fresh installation, or a
database moved to a server, kept a Supervisor account anyone who read the documentation could
open. The account is now flagged as having a provisional password (see 0047): until its owner
chooses another one, the API refuses everything but the password change.

Only an account that still holds the password hash of 0046 is flagged: if the password was
already changed, the hash is different and nothing happens. 0046 is not edited, since it is
already applied on the databases that exist.

Revision ID: 0063
Revises: 0062
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0063"
down_revision: str | None = "0062"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The hash 0046 stores for the password `admin`.
SEED_HASH = "$argon2id$v=19$m=65536,t=3,p=4$gD5iSSGpn8kftXGvFWLizA$9m1NRpXwTD2S/WmjWl9/M049np+F20vmGblvGgS77F0"


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE "UTILISATEUR"
        SET "BL_MOT_DE_PASSE_PROVISOIRE" = true
        WHERE "LN_EMAIL" = 'admin@aerosafe.com'
          AND "LB_HASH_MOT_DE_PASSE" = '{SEED_HASH}'
          AND "DT_ANONYMISATION" IS NULL
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        UPDATE "UTILISATEUR"
        SET "BL_MOT_DE_PASSE_PROVISOIRE" = false
        WHERE "LN_EMAIL" = 'admin@aerosafe.com'
          AND "LB_HASH_MOT_DE_PASSE" = '{SEED_HASH}'
        """
    )
