"""Skill trust tiers: where a skill came from, what it can do, and whether the founder reviewed it (C2/C1)."""
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE shared.skills
      ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'own',
      ADD COLUMN IF NOT EXISTS trust_tier text NOT NULL DEFAULT 'own' CHECK (trust_tier IN ('own','imported_vetted','unreviewed')),
      ADD COLUMN IF NOT EXISTS capabilities jsonb NOT NULL DEFAULT '[]',
      ADD COLUMN IF NOT EXISTS scan jsonb NOT NULL DEFAULT '{}',
      ADD COLUMN IF NOT EXISTS content_hash text,
      ADD COLUMN IF NOT EXISTS reviewed_at timestamptz,
      ADD COLUMN IF NOT EXISTS reviewed_by text""")


def downgrade() -> None:
    op.execute("""ALTER TABLE shared.skills DROP COLUMN IF EXISTS source, DROP COLUMN IF EXISTS trust_tier, DROP COLUMN IF EXISTS capabilities,
      DROP COLUMN IF EXISTS scan, DROP COLUMN IF EXISTS content_hash, DROP COLUMN IF EXISTS reviewed_at, DROP COLUMN IF EXISTS reviewed_by""")
