"""Add immutable private property comparison records.

Revision ID: f6a7b8c9d0e1
Revises: f5a6b7c8d9e0
"""

from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "listing_comparison_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_listing_comparison_records_user_id", "listing_comparison_records", ["user_id"])


def downgrade():
    op.drop_index("ix_listing_comparison_records_user_id", table_name="listing_comparison_records")
    op.drop_table("listing_comparison_records")
