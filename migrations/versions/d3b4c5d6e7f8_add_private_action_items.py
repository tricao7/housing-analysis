"""Add private agent action items linked to optional clients and listings.

Revision ID: d3b4c5d6e7f8
Revises: c2a3b4c5d6e7
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "d3b4c5d6e7f8"
down_revision = "c2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade():
    priority = postgresql.ENUM("high", "normal", "low", name="actionitempriority", create_type=False)
    status = postgresql.ENUM("open", "completed", "canceled", name="actionitemstatus", create_type=False)
    priority.create(op.get_bind(), checkfirst=True)
    status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "action_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("client_matter_id", sa.Integer(), nullable=True),
        sa.Column("listing_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("priority", priority, nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["client_matter_id"], ["client_matters.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["listing_id"], ["listings.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_action_items_user_id", "action_items", ["user_id"])
    op.create_index("ix_action_items_client_matter_id", "action_items", ["client_matter_id"])
    op.create_index("ix_action_items_listing_id", "action_items", ["listing_id"])
    op.create_index("ix_action_items_due_on", "action_items", ["due_on"])


def downgrade():
    op.drop_index("ix_action_items_due_on", table_name="action_items")
    op.drop_index("ix_action_items_listing_id", table_name="action_items")
    op.drop_index("ix_action_items_client_matter_id", table_name="action_items")
    op.drop_index("ix_action_items_user_id", table_name="action_items")
    op.drop_table("action_items")
    postgresql.ENUM(name="actionitemstatus").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="actionitempriority").drop(op.get_bind(), checkfirst=True)
