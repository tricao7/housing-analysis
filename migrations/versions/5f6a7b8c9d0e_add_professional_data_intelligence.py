"""Add public-data provenance and county parcel research records.

Revision ID: 5f6a7b8c9d0e
Revises: 4e5f6a7b8c9d
"""

import sqlalchemy as sa
from alembic import op

revision = "5f6a7b8c9d0e"
down_revision = "4e5f6a7b8c9d"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        for value in ("bps", "bls", "fhfa", "hud", "hmda", "fema"):
            op.execute(f"ALTER TYPE factorsource ADD VALUE IF NOT EXISTS '{value}'")
    coverage_status = sa.Enum("available", "partial", "unavailable", "error", name="coveragestatus")
    parcel_source = sa.Enum(
        "san_diego_gis", "los_angeles_gis", "orange_county_availability", name="parcelsource"
    )
    op.create_table(
        "data_source_coverage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("series_code", sa.String(length=64), nullable=False),
        sa.Column("geography", sa.String(length=64), nullable=False),
        sa.Column("cadence", sa.String(length=32), nullable=False),
        sa.Column("license_label", sa.String(length=128), nullable=False),
        sa.Column("source_url", sa.String(length=1024), nullable=True),
        sa.Column("status", coverage_status, nullable=False),
        sa.Column("latest_observation_date", sa.Date(), nullable=True),
        sa.Column("refreshed_at", sa.DateTime(), nullable=False),
        sa.Column("region_count", sa.Integer(), nullable=False),
        sa.Column("warning", sa.Text(), nullable=True),
        sa.UniqueConstraint("source", "series_code", "geography", name="uq_data_source_coverage"),
    )
    op.create_index("ix_data_source_coverage_source", "data_source_coverage", ["source"])
    op.create_table(
        "parcel_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("county", sa.String(length=64), nullable=False),
        sa.Column("source", parcel_source, nullable=False),
        sa.Column("parcel_number", sa.String(length=64), nullable=False),
        sa.Column("situs_address", sa.String(length=255), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=10), nullable=True),
        sa.Column("land_use", sa.String(length=128), nullable=True),
        sa.Column("zoning", sa.String(length=128), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("source_url", sa.String(length=1024), nullable=False),
        sa.Column("observed_at", sa.Date(), nullable=True),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("county", "parcel_number", name="uq_parcel_record_county_apn"),
    )
    op.create_index("ix_parcel_record_county_address", "parcel_records", ["county", "situs_address"])
    op.create_table(
        "property_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcel_records.id"), nullable=False),
        sa.Column("source_reference", sa.String(length=255), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=True),
        sa.Column("sale_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("document_type", sa.String(length=128), nullable=True),
        sa.Column("source_url", sa.String(length=1024), nullable=False),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("parcel_id", "source_reference", name="uq_property_transaction_source"),
    )
    op.create_index("ix_property_transactions_parcel_id", "property_transactions", ["parcel_id"])


def downgrade():
    op.drop_table("property_transactions")
    op.drop_table("parcel_records")
    op.drop_table("data_source_coverage")
    # PostgreSQL enum values cannot be removed safely; they are intentionally retained.
