"""Add private, source-backed rental comparable evidence for tracked listings.

Revision ID: a0e1f2a3b4c5
Revises: 9d0e1f2a3b4c
"""

from alembic import op
import sqlalchemy as sa


revision = "a0e1f2a3b4c5"
down_revision = "9d0e1f2a3b4c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "rental_comparables",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("listing_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("address_label", sa.String(length=255), nullable=False),
        sa.Column("city", sa.String(length=120), nullable=False),
        sa.Column("state", sa.String(length=2), nullable=False),
        sa.Column("postal_code", sa.String(length=10), nullable=True),
        sa.Column("property_type", sa.String(length=64), nullable=True),
        sa.Column("bedrooms", sa.Integer(), nullable=True),
        sa.Column("bathrooms", sa.Float(), nullable=True),
        sa.Column("square_feet", sa.Integer(), nullable=True),
        sa.Column("monthly_rent", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("source_label", sa.String(length=120), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["listing_id"], ["listings.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rental_comparables_listing_id", "rental_comparables", ["listing_id"])
    op.create_index("ix_rental_comparables_user_id", "rental_comparables", ["user_id"])
    op.create_index("ix_rental_comparables_observed_on", "rental_comparables", ["observed_on"])


def downgrade():
    op.drop_index("ix_rental_comparables_observed_on", table_name="rental_comparables")
    op.drop_index("ix_rental_comparables_user_id", table_name="rental_comparables")
    op.drop_index("ix_rental_comparables_listing_id", table_name="rental_comparables")
    op.drop_table("rental_comparables")
