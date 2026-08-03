"""Add explicit, auditable rental-comparable adjustments.

Revision ID: e4f5a6b7c8d9
Revises: d3b4c5d6e7f8
"""

from alembic import op
import sqlalchemy as sa


revision = "e4f5a6b7c8d9"
down_revision = "d3b4c5d6e7f8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "rental_comparables",
        sa.Column("monthly_adjustment", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
    )
    op.add_column("rental_comparables", sa.Column("adjustment_notes", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("rental_comparables", "adjustment_notes")
    op.drop_column("rental_comparables", "monthly_adjustment")
