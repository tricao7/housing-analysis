"""Add privacy-minimized client matters and optional listing association.

Revision ID: c2a3b4c5d6e7
Revises: b1f2a3b4c5d6
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "c2a3b4c5d6e7"
down_revision = "b1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade():
    # The type is shared between explicit creation and the table column. Disabling the column's
    # automatic create prevents a second CREATE TYPE on PostgreSQL after checkfirst succeeds.
    client_stage = postgresql.ENUM(
        "prospect", "active", "closed", "archived", name="clientmatterstage", create_type=False
    )
    client_stage.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "client_matters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("stage", client_stage, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "display_name", name="uq_client_matter_user_name"),
    )
    op.create_index("ix_client_matters_user_id", "client_matters", ["user_id"])
    op.add_column("listings", sa.Column("client_matter_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_listings_client_matter_id_client_matters",
        "listings",
        "client_matters",
        ["client_matter_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_listings_client_matter_id", "listings", ["client_matter_id"])


def downgrade():
    op.drop_index("ix_listings_client_matter_id", table_name="listings")
    op.drop_constraint("fk_listings_client_matter_id_client_matters", "listings", type_="foreignkey")
    op.drop_column("listings", "client_matter_id")
    op.drop_index("ix_client_matters_user_id", table_name="client_matters")
    op.drop_table("client_matters")
    postgresql.ENUM(name="clientmatterstage").drop(op.get_bind(), checkfirst=True)
