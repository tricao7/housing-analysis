"""Add achieved-rent evidence to private listing outcomes.

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
"""

from alembic import op
import sqlalchemy as sa


revision = "f5a6b7c8d9e0"
down_revision = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("listings", sa.Column("achieved_monthly_rent", sa.Numeric(precision=12, scale=2), nullable=True))
    op.add_column("listings", sa.Column("achieved_rent_observed_on", sa.Date(), nullable=True))
    op.add_column("listings", sa.Column("outcome_notes", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("listings", "outcome_notes")
    op.drop_column("listings", "achieved_rent_observed_on")
    op.drop_column("listings", "achieved_monthly_rent")
