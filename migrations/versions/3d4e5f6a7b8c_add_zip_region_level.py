"""Make the existing PostgreSQL region enum compatible with ZIP ingestion.

Revision ID: 3d4e5f6a7b8c
Revises: 2c3d4e5f6a7b
"""

from alembic import op

revision = "3d4e5f6a7b8c"
down_revision = "2c3d4e5f6a7b"
branch_labels = None
depends_on = None


def upgrade():
    # Existing local databases were created before ZIP was added to RegionLevel. PostgreSQL
    # enums can only grow safely, so this is intentionally a forward-only schema adjustment.
    op.execute("ALTER TYPE regionlevel ADD VALUE IF NOT EXISTS 'zip'")


def downgrade():
    # PostgreSQL does not support removing an enum value without a table/type rewrite.
    pass
