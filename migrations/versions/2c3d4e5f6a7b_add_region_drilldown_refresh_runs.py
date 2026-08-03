"""Add ZIP-to-metro drill-down and refresh audit records.

Revision ID: 2c3d4e5f6a7b
Revises: 8a7d9b0c1e2f
"""

import sqlalchemy as sa
from alembic import op

revision = "2c3d4e5f6a7b"
down_revision = "8a7d9b0c1e2f"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("regions") as batch:
        batch.add_column(sa.Column("parent_region_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_regions_parent_region", "regions", ["parent_region_id"], ["id"])
        batch.create_index("ix_regions_parent_region_id", ["parent_region_id"])
    op.create_table(
        "data_refresh_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("running", "succeeded", "failed", "skipped", name="refreshstatus"),
            nullable=False,
        ),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_data_refresh_runs_started_at", "data_refresh_runs", ["started_at"])


def downgrade():
    op.drop_table("data_refresh_runs")
    with op.batch_alter_table("regions") as batch:
        batch.drop_index("ix_regions_parent_region_id")
        batch.drop_constraint("fk_regions_parent_region", type_="foreignkey")
        batch.drop_column("parent_region_id")
