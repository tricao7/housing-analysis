"""Store official public parcel geometry and a map-ready centroid.

Revision ID: 6a7b8c9d0e1f
Revises: 5f6a7b8c9d0e
"""

import sqlalchemy as sa
from alembic import op

revision = "6a7b8c9d0e1f"
down_revision = "5f6a7b8c9d0e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("parcel_records", sa.Column("geometry", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("parcel_records", "geometry")
