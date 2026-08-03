"""Add private workspaces and reproducible area intelligence snapshots.

Revision ID: 8a7d9b0c1e2f
Revises: 47330fa7f234
"""

import sqlalchemy as sa
from alembic import op

revision = "8a7d9b0c1e2f"
down_revision = "47330fa7f234"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=True),
        sa.Column("display_name", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.execute("INSERT INTO users (email, display_name, created_at) VALUES ('local-admin@housing-intelligence.invalid', 'Local admin', CURRENT_TIMESTAMP)")

    op.create_table(
        "oauth_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("provider_user_id", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("provider", "provider_user_id", name="uq_oauth_identity"),
    )
    op.create_index("ix_oauth_identities_user_id", "oauth_identities", ["user_id"])

    with op.batch_alter_table("listings") as batch:
        batch.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_listings_user", "users", ["user_id"], ["id"])
        batch.create_index("ix_listings_user_id", ["user_id"])
    with op.batch_alter_table("lenders") as batch:
        batch.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_lenders_user", "users", ["user_id"], ["id"])
        batch.create_index("ix_lenders_user_id", ["user_id"])
    op.execute("UPDATE listings SET user_id = (SELECT id FROM users WHERE email = 'local-admin@housing-intelligence.invalid') WHERE user_id IS NULL")
    op.execute("UPDATE lenders SET user_id = (SELECT id FROM users WHERE email = 'local-admin@housing-intelligence.invalid') WHERE user_id IS NULL")
    with op.batch_alter_table("listings") as batch:
        batch.alter_column("user_id", nullable=False)
    with op.batch_alter_table("lenders") as batch:
        batch.alter_column("user_id", nullable=False)

    op.create_table(
        "saved_areas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("region_id", sa.Integer(), sa.ForeignKey("regions.id"), nullable=False),
        sa.Column("status", sa.Enum("researching", "focused", "monitoring", "archived", name="savedareastatus"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "region_id", name="uq_saved_area_user_region"),
    )
    op.create_index("ix_saved_areas_user_id", "saved_areas", ["user_id"])
    op.create_index("ix_saved_areas_region_id", "saved_areas", ["region_id"])
    op.create_table(
        "area_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("region_id", sa.Integer(), sa.ForeignKey("regions.id"), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("scoring_version", sa.String(32), nullable=False),
        sa.Column("opportunity_score", sa.Float(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("growth_score", sa.Float(), nullable=True),
        sa.Column("rental_demand_score", sa.Float(), nullable=True),
        sa.Column("affordability_score", sa.Float(), nullable=True),
        sa.Column("risk_score", sa.Float(), nullable=True),
        sa.Column("recommendation", sa.Enum("focus", "monitor", "avoid", name="arearecommendation"), nullable=False),
        sa.Column("freshness_days", sa.Integer(), nullable=False),
        sa.Column("missing_inputs", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("region_id", "as_of_date", "scoring_version", name="uq_area_snapshot_run"),
    )
    op.create_index("ix_area_snapshots_region_id", "area_snapshots", ["region_id"])
    op.create_table(
        "area_briefs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("snapshot_id", sa.Integer(), sa.ForeignKey("area_snapshots.id"), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("prompt_inputs", sa.JSON(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_area_briefs_user_id", "area_briefs", ["user_id"])
    op.create_index("ix_area_briefs_snapshot_id", "area_briefs", ["snapshot_id"])


def downgrade():
    op.drop_table("area_briefs")
    op.drop_table("area_snapshots")
    op.drop_table("saved_areas")
    with op.batch_alter_table("lenders") as batch:
        batch.drop_index("ix_lenders_user_id")
        batch.drop_constraint("fk_lenders_user", type_="foreignkey")
        batch.drop_column("user_id")
    with op.batch_alter_table("listings") as batch:
        batch.drop_index("ix_listings_user_id")
        batch.drop_constraint("fk_listings_user", type_="foreignkey")
        batch.drop_column("user_id")
    op.drop_table("oauth_identities")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
