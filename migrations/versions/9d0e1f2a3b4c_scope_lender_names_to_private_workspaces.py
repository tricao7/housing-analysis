"""Scope lender names to a user workspace instead of the entire installation.

Revision ID: 9d0e1f2a3b4c
Revises: 8c9d0e1f2a3b
"""

from alembic import op

revision = "9d0e1f2a3b4c"
down_revision = "8c9d0e1f2a3b"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("lenders_name_key", "lenders", type_="unique")
    op.create_unique_constraint("uq_lender_user_name", "lenders", ["user_id", "name"])


def downgrade():
    op.drop_constraint("uq_lender_user_name", "lenders", type_="unique")
    op.create_unique_constraint("lenders_name_key", "lenders", ["name"])
