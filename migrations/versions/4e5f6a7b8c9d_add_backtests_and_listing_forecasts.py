"""Add appreciation backtests and listing forecast outcomes.

Revision ID: 4e5f6a7b8c9d
Revises: 3d4e5f6a7b8c
"""

import sqlalchemy as sa
from alembic import op

revision = "4e5f6a7b8c9d"
down_revision = "3d4e5f6a7b8c"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("listings") as batch:
        batch.add_column(sa.Column("listed_on", sa.Date(), nullable=True))
        batch.add_column(sa.Column("actual_sale_price", sa.Numeric(12, 2), nullable=True))
        batch.add_column(sa.Column("actual_sold_on", sa.Date(), nullable=True))
    op.create_table(
        "appreciation_backtest_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("model_type", sa.String(64), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False),
        sa.Column("evaluation_start", sa.Date(), nullable=False),
        sa.Column("evaluation_end", sa.Date(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("mae", sa.Float(), nullable=False),
        sa.Column("baseline_mae", sa.Float(), nullable=False),
        sa.Column("directional_accuracy", sa.Float(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "appreciation_backtest_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("appreciation_backtest_runs.id"), nullable=False),
        sa.Column("region_id", sa.Integer(), sa.ForeignKey("regions.id"), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("predicted_appreciation", sa.Float(), nullable=False),
        sa.Column("actual_appreciation", sa.Float(), nullable=False),
        sa.Column("baseline_prediction", sa.Float(), nullable=False),
        sa.Column("absolute_error", sa.Float(), nullable=False),
        sa.Column("direction_correct", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("run_id", "region_id", "as_of_date", name="uq_backtest_result"),
    )
    op.create_index("ix_appreciation_backtest_results_region_id", "appreciation_backtest_results", ["region_id"])
    op.create_table(
        "listing_forecasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("region_id", sa.Integer(), sa.ForeignKey("regions.id"), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("horizon_months", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("predicted_appreciation", sa.Float(), nullable=False),
        sa.Column("expected_market_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("actual_zip_appreciation", sa.Float(), nullable=True),
        sa.Column("actual_market_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("actual_property_appreciation", sa.Float(), nullable=True),
        sa.Column("actual_sale_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("listing_id", "as_of_date", "model_version", name="uq_listing_forecast"),
    )
    op.create_index("ix_listing_forecasts_listing_id", "listing_forecasts", ["listing_id"])


def downgrade():
    op.drop_table("listing_forecasts")
    op.drop_table("appreciation_backtest_results")
    op.drop_table("appreciation_backtest_runs")
    with op.batch_alter_table("listings") as batch:
        batch.drop_column("actual_sold_on")
        batch.drop_column("actual_sale_price")
        batch.drop_column("listed_on")
