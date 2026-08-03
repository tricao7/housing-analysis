"""Add private, configurable rental-comparable standards.

Revision ID: 0a1b2c3d4e5f
Revises: f6a7b8c9d0e1
"""

from alembic import op
import sqlalchemy as sa


revision = "0a1b2c3d4e5f"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "rent_comp_policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("min_matching_comps", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("max_age_days", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("max_square_feet_variance_pct", sa.Float(), nullable=False, server_default="25"),
        sa.Column("max_bathroom_variance", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("require_same_property_type", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("require_same_bedrooms", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_rent_comp_policies_user_id", "rent_comp_policies", ["user_id"])


def downgrade():
    op.drop_index("ix_rent_comp_policies_user_id", table_name="rent_comp_policies")
    op.drop_table("rent_comp_policies")
