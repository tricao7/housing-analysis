"""A specific home the user is manually tracking as a potential purchase."""

import enum
from datetime import datetime

from app.extensions import db


class ListingDecisionStatus(str, enum.Enum):
    RESEARCHING = "researching"
    PURSUING = "pursuing"
    OFFERED = "offered"
    UNDER_CONTRACT = "under_contract"
    ACQUIRED = "acquired"
    PASSED = "passed"
    ARCHIVED = "archived"


class Listing(db.Model):
    """A candidate property, entered by hand (no MLS integration is in scope).

    Linking to a Region is optional (`region_id` nullable) since the user may want to save a
    listing before it's clear which county/metro it should roll up under, or in an area with
    no matching Zillow region.
    """

    __tablename__ = "listings"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    user = db.relationship("User", back_populates="listings")

    client_matter_id = db.Column(
        db.Integer, db.ForeignKey("client_matters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    client_matter = db.relationship("ClientMatter", back_populates="listings")
    action_items = db.relationship("ActionItem", back_populates="listing")

    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=True)
    region = db.relationship("Region", back_populates="listings")

    address_line1 = db.Column(db.String(255), nullable=False)
    address_line2 = db.Column(db.String(255))
    city = db.Column(db.String(120), nullable=False)
    state = db.Column(db.String(2), nullable=False)
    postal_code = db.Column(db.String(10))

    list_price = db.Column(db.Numeric(12, 2), nullable=False)
    listed_on = db.Column(db.Date, nullable=True)
    actual_sale_price = db.Column(db.Numeric(12, 2), nullable=True)
    actual_sold_on = db.Column(db.Date, nullable=True)
    # Actual operating outcome is separate from projected rent and contains no tenant/contact
    # data.  It lets an agent compare a documented decision with a later verified result.
    achieved_monthly_rent = db.Column(db.Numeric(12, 2), nullable=True)
    achieved_rent_observed_on = db.Column(db.Date, nullable=True)
    outcome_notes = db.Column(db.Text, nullable=True)

    property_type = db.Column(db.String(64))
    bedrooms = db.Column(db.Integer)
    bathrooms = db.Column(db.Float)
    square_feet = db.Column(db.Integer)
    year_built = db.Column(db.Integer)

    # Manually-entered operating assumptions for transparent rental underwriting. None means
    # unknown, not zero; the buy-box evaluator keeps cash flow unresolved in that case.
    estimated_monthly_rent = db.Column(db.Numeric(12, 2), nullable=True)
    annual_property_tax = db.Column(db.Numeric(12, 2), nullable=True)
    annual_insurance = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_hoa = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_property_management = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_utilities = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_maintenance = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_capital_reserve = db.Column(db.Numeric(12, 2), nullable=True)
    monthly_turnover_reserve = db.Column(db.Numeric(12, 2), nullable=True)

    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime, server_default=db.func.now(), onupdate=db.func.now(), nullable=False
    )

    loan_scenarios = db.relationship(
        "LoanScenario", back_populates="listing", cascade="all, delete-orphan",
        order_by="LoanScenario.created_at",
    )
    forecasts = db.relationship(
        "ListingForecast", back_populates="listing", cascade="all, delete-orphan",
        order_by="ListingForecast.created_at.desc()",
    )
    decisions = db.relationship(
        "ListingDecision",
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="ListingDecision.created_at.desc()",
    )
    rental_comparables = db.relationship(
        "RentalComparable",
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="RentalComparable.observed_on.desc(), RentalComparable.created_at.desc()",
    )

    @property
    def full_address(self) -> str:
        line2 = f" {self.address_line2}" if self.address_line2 else ""
        return f"{self.address_line1}{line2}, {self.city}, {self.state} {self.postal_code or ''}".strip()

    def __repr__(self) -> str:
        return f"<Listing {self.full_address!r} ${self.list_price}>"


class ListingDecision(db.Model):
    """An immutable, user-owned property decision with its contemporaneous evidence."""

    __tablename__ = "listing_decisions"

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    status = db.Column(
        db.Enum(ListingDecisionStatus, values_callable=lambda enum_cls: [item.value for item in enum_cls]),
        nullable=False,
    )
    notes = db.Column(db.Text, nullable=True)
    buy_box_snapshot = db.Column(db.JSON, nullable=False, default=dict)
    underwriting_snapshot = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    listing = db.relationship("Listing", back_populates="decisions")
    user = db.relationship("User", back_populates="listing_decisions")


class RentalComparable(db.Model):
    """A private, agent-entered rental comparable for one tracked listing.

    The record intentionally contains property-level rental evidence only.  It does not
    store owner, tenant, contact, or enrichment data, and it is never shared outside the
    owning workspace.
    """

    __tablename__ = "rental_comparables"
    __table_args__ = (
        db.UniqueConstraint(
            "listing_id",
            "import_fingerprint",
            name="uq_rental_comparable_listing_import_fingerprint",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    address_label = db.Column(db.String(255), nullable=False)
    city = db.Column(db.String(120), nullable=False)
    state = db.Column(db.String(2), nullable=False)
    postal_code = db.Column(db.String(10), nullable=True)
    property_type = db.Column(db.String(64), nullable=True)
    bedrooms = db.Column(db.Integer, nullable=True)
    bathrooms = db.Column(db.Float, nullable=True)
    square_feet = db.Column(db.Integer, nullable=True)
    monthly_rent = db.Column(db.Numeric(12, 2), nullable=False)
    # A deliberate manual adjustment is distinct from observed rent. Zero preserves the raw
    # source value; any non-zero value needs an agent rationale in ``adjustment_notes``.
    monthly_adjustment = db.Column(db.Numeric(12, 2), nullable=False, server_default="0")
    adjustment_notes = db.Column(db.Text, nullable=True)
    observed_on = db.Column(db.Date, nullable=False, index=True)
    source_label = db.Column(db.String(120), nullable=False)
    source_url = db.Column(db.String(2048), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    # CSV imports use a deterministic row hash for re-runnable, no-duplicate imports. Manual
    # entries deliberately leave this nullable so agents may record similar properties by hand.
    import_fingerprint = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime, server_default=db.func.now(), onupdate=db.func.now(), nullable=False
    )

    listing = db.relationship("Listing", back_populates="rental_comparables")
    user = db.relationship("User", back_populates="rental_comparables")

    @property
    def adjusted_monthly_rent(self):
        """Observed rent plus an explicit agent adjustment; never an opaque replacement."""
        return self.monthly_rent + (self.monthly_adjustment or 0)
