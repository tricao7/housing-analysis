"""Add immutable private property decision records.

Revision ID: 8c9d0e1f2a3b
Revises: 7b8c9d0e1f2a
"""

import sqlalchemy as sa
from alembic import op

revision = "8c9d0e1f2a3b"
down_revision = "7b8c9d0e1f2a"
branch_labels = None
depends_on = None


def upgrade():
    decision_status = sa.Enum(
        "researching", "pursuing", "offered", "under_contract", "acquired", "passed", "archived",
        name="listingdecisionstatus",
    )
    op.create_table(
        "listing_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", decision_status, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("buy_box_snapshot", sa.JSON(), nullable=False),
        sa.Column("underwriting_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_listing_decisions_listing_id", "listing_decisions", ["listing_id"])
    op.create_index("ix_listing_decisions_user_id", "listing_decisions", ["user_id"])


def downgrade():
    op.drop_table("listing_decisions")
