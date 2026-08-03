"""Add private acquisition criteria and manually-entered operating inputs.

Revision ID: 7b8c9d0e1f2a
Revises: 6a7b8c9d0e1f
"""

import sqlalchemy as sa
from alembic import op

revision = "7b8c9d0e1f2a"
down_revision = "6a7b8c9d0e1f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "buy_boxes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("target_state", sa.String(length=2), nullable=True),
        sa.Column("target_city", sa.String(length=120), nullable=True),
        sa.Column("property_types", sa.JSON(), nullable=False),
        sa.Column("min_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("max_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("min_bedrooms", sa.Integer(), nullable=True),
        sa.Column("min_bathrooms", sa.Float(), nullable=True),
        sa.Column("min_square_feet", sa.Integer(), nullable=True),
        sa.Column("min_year_built", sa.Integer(), nullable=True),
        sa.Column("down_payment_pct", sa.Float(), nullable=False),
        sa.Column("interest_rate_pct", sa.Float(), nullable=False),
        sa.Column("loan_term_years", sa.Integer(), nullable=False),
        sa.Column("vacancy_rate_pct", sa.Float(), nullable=False),
        sa.Column("min_monthly_cash_flow", sa.Numeric(12, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_buy_box_user_name"),
    )
    op.create_index("ix_buy_boxes_user_id", "buy_boxes", ["user_id"])
    for column in (
        sa.Column("estimated_monthly_rent", sa.Numeric(12, 2), nullable=True),
        sa.Column("annual_property_tax", sa.Numeric(12, 2), nullable=True),
        sa.Column("annual_insurance", sa.Numeric(12, 2), nullable=True),
        sa.Column("monthly_hoa", sa.Numeric(12, 2), nullable=True),
        sa.Column("monthly_maintenance", sa.Numeric(12, 2), nullable=True),
    ):
        op.add_column("listings", column)


def downgrade():
    for column in (
        "monthly_maintenance",
        "monthly_hoa",
        "annual_insurance",
        "annual_property_tax",
        "estimated_monthly_rent",
    ):
        op.drop_column("listings", column)
    op.drop_index("ix_buy_boxes_user_id", table_name="buy_boxes")
    op.drop_table("buy_boxes")
