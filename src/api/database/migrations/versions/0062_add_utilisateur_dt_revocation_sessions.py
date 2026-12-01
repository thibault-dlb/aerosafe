"""Add UTILISATEUR.DT_REVOCATION_SESSIONS: the instant the sessions of the account were ended.

Ending the sessions of an account (a password change, a deactivation, an anonymisation)
revoked its refresh tokens, but its access tokens, which last 15 minutes and are signed, stayed
valid until they expired: a stolen token kept working after the owner changed the password. The
API now rejects an access token issued before this instant. NULL means no session was ever
ended: every token of the account counts. The column is nullable and has no default, so no row
is rewritten and the lock is brief.

Revision ID: 0062
Revises: 0061
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('ALTER TABLE "UTILISATEUR" ADD COLUMN "DT_REVOCATION_SESSIONS" TIMESTAMPTZ')
    op.execute(
        'COMMENT ON COLUMN "UTILISATEUR"."DT_REVOCATION_SESSIONS" IS '
        "'Instant où les sessions du compte ont été terminées (changement de mot de passe, "
        "désactivation, anonymisation) : un jeton d''accès émis avant est refusé ; "
        "NULL si aucune session n''a jamais été terminée.'"
    )


def downgrade() -> None:
    op.execute('ALTER TABLE "UTILISATEUR" DROP COLUMN "DT_REVOCATION_SESSIONS"')
