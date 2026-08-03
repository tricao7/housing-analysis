"""Allow rental-comparable CSV imports to be safely re-run without duplicates.

Revision ID: b1f2a3b4c5d6
Revises: a0e1f2a3b4c5
"""

from alembic import op
import sqlalchemy as sa


revision = "b1f2a3b4c5d6"
down_revision = "a0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rental_comparables", sa.Column("import_fingerprint", sa.String(length=64), nullable=True))
    op.create_unique_constraint(
        "uq_rental_comparable_listing_import_fingerprint",
        "rental_comparables",
        ["listing_id", "import_fingerprint"],
    )


def downgrade():
    op.drop_constraint(
        "uq_rental_comparable_listing_import_fingerprint",
        "rental_comparables",
        type_="unique",
    )
    op.drop_column("rental_comparables", "import_fingerprint")
