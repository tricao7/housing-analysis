"""Provenance and public parcel records used by the professional-data workspace."""

import enum
from datetime import datetime

from app.extensions import db


class CoverageStatus(str, enum.Enum):
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


class DataSourceCoverage(db.Model):
    """Latest documented availability for a source/series/geography combination."""

    __tablename__ = "data_source_coverage"
    __table_args__ = (
        db.UniqueConstraint(
            "source", "series_code", "geography", name="uq_data_source_coverage"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    source = db.Column(db.String(32), nullable=False, index=True)
    series_code = db.Column(db.String(64), nullable=False, default="coverage")
    geography = db.Column(db.String(64), nullable=False, default="national")
    cadence = db.Column(db.String(32), nullable=False)
    license_label = db.Column(db.String(128), nullable=False, default="Public source")
    source_url = db.Column(db.String(1024), nullable=True)
    status = db.Column(
        db.Enum(CoverageStatus, values_callable=lambda enum_cls: [item.value for item in enum_cls]),
        nullable=False,
        default=CoverageStatus.UNAVAILABLE,
    )
    latest_observation_date = db.Column(db.Date, nullable=True)
    refreshed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    region_count = db.Column(db.Integer, nullable=False, default=0)
    warning = db.Column(db.Text, nullable=True)


class ParcelSource(str, enum.Enum):
    SAN_DIEGO_GIS = "san_diego_gis"
    LOS_ANGELES_GIS = "los_angeles_gis"
    ORANGE_COUNTY_AVAILABILITY = "orange_county_availability"


class ParcelRecord(db.Model):
    """Public, non-PII parcel facts returned by an official county GIS service."""

    __tablename__ = "parcel_records"
    __table_args__ = (
        db.UniqueConstraint("county", "parcel_number", name="uq_parcel_record_county_apn"),
        db.Index("ix_parcel_record_county_address", "county", "situs_address"),
    )

    id = db.Column(db.Integer, primary_key=True)
    county = db.Column(db.String(64), nullable=False, index=True)
    source = db.Column(
        db.Enum(ParcelSource, values_callable=lambda enum_cls: [item.value for item in enum_cls]),
        nullable=False,
    )
    parcel_number = db.Column(db.String(64), nullable=False)
    situs_address = db.Column(db.String(255), nullable=True)
    city = db.Column(db.String(120), nullable=True)
    postal_code = db.Column(db.String(10), nullable=True)
    land_use = db.Column(db.String(128), nullable=True)
    zoning = db.Column(db.String(128), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    geometry = db.Column(db.JSON, nullable=True)
    source_url = db.Column(db.String(1024), nullable=False)
    observed_at = db.Column(db.Date, nullable=True)
    attributes = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    transactions = db.relationship(
        "PropertyTransaction",
        back_populates="parcel",
        cascade="all, delete-orphan",
        order_by="PropertyTransaction.transaction_date.desc()",
    )


class PropertyTransaction(db.Model):
    """Publicly exposed parcel transaction facts; never borrower or owner contact information."""

    __tablename__ = "property_transactions"
    __table_args__ = (
        db.UniqueConstraint("parcel_id", "source_reference", name="uq_property_transaction_source"),
    )

    id = db.Column(db.Integer, primary_key=True)
    parcel_id = db.Column(db.Integer, db.ForeignKey("parcel_records.id"), nullable=False, index=True)
    source_reference = db.Column(db.String(255), nullable=False)
    transaction_date = db.Column(db.Date, nullable=True)
    sale_price = db.Column(db.Numeric(14, 2), nullable=True)
    document_type = db.Column(db.String(128), nullable=True)
    source_url = db.Column(db.String(1024), nullable=False)
    attributes = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    parcel = db.relationship("ParcelRecord", back_populates="transactions")
