"""Add explicit recurring operating-cost inputs for conservative underwriting.

Revision ID: 1b2c3d4e5f6a
Revises: 0a1b2c3d4e5f
"""

from alembic import op
import sqlalchemy as sa


revision = "1b2c3d4e5f6a"
down_revision = "0a1b2c3d4e5f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("listings", sa.Column("monthly_property_management", sa.Numeric(12, 2), nullable=True))
    op.add_column("listings", sa.Column("monthly_utilities", sa.Numeric(12, 2), nullable=True))
    op.add_column("listings", sa.Column("monthly_capital_reserve", sa.Numeric(12, 2), nullable=True))
    op.add_column("listings", sa.Column("monthly_turnover_reserve", sa.Numeric(12, 2), nullable=True))


def downgrade():
    op.drop_column("listings", "monthly_turnover_reserve")
    op.drop_column("listings", "monthly_capital_reserve")
    op.drop_column("listings", "monthly_utilities")
    op.drop_column("listings", "monthly_property_management")
