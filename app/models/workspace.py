"""Private saved-area records and reproducible market recommendations."""

import enum
from datetime import datetime

from app.extensions import db


class SavedAreaStatus(str, enum.Enum):
    RESEARCHING = "researching"
    FOCUSED = "focused"
    MONITORING = "monitoring"
    ARCHIVED = "archived"


class AreaRecommendation(str, enum.Enum):
    FOCUS = "focus"
    MONITOR = "monitor"
    AVOID = "avoid"


class ClientMatterStage(str, enum.Enum):
    PROSPECT = "prospect"
    ACTIVE = "active"
    CLOSED = "closed"
    ARCHIVED = "archived"


class ActionItemStatus(str, enum.Enum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELED = "canceled"


class ActionItemPriority(str, enum.Enum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class RentCompPolicy(db.Model):
    """One private, explicit set of rental-comp matching standards per agent workspace.

    Defaults preserve the conservative public methodology.  Agents may make the policy stricter
    or adapt it to their operating area, but every decision and comparison captures the exact
    values used so a later settings edit cannot rewrite prior evidence.
    """

    __tablename__ = "rent_comp_policies"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True)
    min_matching_comps = db.Column(db.Integer, nullable=False, default=3)
    max_age_days = db.Column(db.Integer, nullable=False, default=180)
    max_square_feet_variance_pct = db.Column(db.Float, nullable=False, default=25.0)
    max_bathroom_variance = db.Column(db.Float, nullable=False, default=0.5)
    require_same_property_type = db.Column(db.Boolean, nullable=False, default=True)
    require_same_bedrooms = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="rent_comp_policy")


class ClientMatter(db.Model):
    """A privacy-minimized, user-owned client matter for organizing property work.

    This is deliberately not a contact-enrichment CRM: it records only a client/matter label,
    working stage, and agent notes. Contact information remains outside the application.
    """

    __tablename__ = "client_matters"
    __table_args__ = (db.UniqueConstraint("user_id", "display_name", name="uq_client_matter_user_name"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    display_name = db.Column(db.String(120), nullable=False)
    stage = db.Column(
        db.Enum(ClientMatterStage, values_callable=lambda c: [v.value for v in c]),
        nullable=False,
        default=ClientMatterStage.PROSPECT,
    )
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="client_matters")
    listings = db.relationship("Listing", back_populates="client_matter")
    action_items = db.relationship("ActionItem", back_populates="client_matter")


class ActionItem(db.Model):
    """A private follow-up action that keeps a client or property decision moving."""

    __tablename__ = "action_items"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    client_matter_id = db.Column(
        db.Integer, db.ForeignKey("client_matters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    listing_id = db.Column(
        db.Integer, db.ForeignKey("listings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title = db.Column(db.String(255), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    due_on = db.Column(db.Date, nullable=False, index=True)
    priority = db.Column(
        db.Enum(ActionItemPriority, values_callable=lambda c: [v.value for v in c]),
        nullable=False,
        default=ActionItemPriority.NORMAL,
    )
    status = db.Column(
        db.Enum(ActionItemStatus, values_callable=lambda c: [v.value for v in c]),
        nullable=False,
        default=ActionItemStatus.OPEN,
    )
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="action_items")
    client_matter = db.relationship("ClientMatter", back_populates="action_items")
    listing = db.relationship("Listing", back_populates="action_items")


class BuyBox(db.Model):
    """A user's repeatable acquisition criteria and conservative finance assumptions."""

    __tablename__ = "buy_boxes"
    __table_args__ = (db.UniqueConstraint("user_id", "name", name="uq_buy_box_user_name"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    target_state = db.Column(db.String(2), nullable=True)
    target_city = db.Column(db.String(120), nullable=True)
    property_types = db.Column(db.JSON, nullable=False, default=list)
    min_price = db.Column(db.Numeric(12, 2), nullable=True)
    max_price = db.Column(db.Numeric(12, 2), nullable=True)
    min_bedrooms = db.Column(db.Integer, nullable=True)
    min_bathrooms = db.Column(db.Float, nullable=True)
    min_square_feet = db.Column(db.Integer, nullable=True)
    min_year_built = db.Column(db.Integer, nullable=True)
    down_payment_pct = db.Column(db.Float, nullable=False, default=25.0)
    interest_rate_pct = db.Column(db.Float, nullable=False, default=7.0)
    loan_term_years = db.Column(db.Integer, nullable=False, default=30)
    vacancy_rate_pct = db.Column(db.Float, nullable=False, default=5.0)
    min_monthly_cash_flow = db.Column(db.Numeric(12, 2), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="buy_boxes")


class SavedArea(db.Model):
    __tablename__ = "saved_areas"
    __table_args__ = (db.UniqueConstraint("user_id", "region_id", name="uq_saved_area_user_region"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False, index=True)
    status = db.Column(db.Enum(SavedAreaStatus, values_callable=lambda c: [v.value for v in c]), nullable=False, default=SavedAreaStatus.RESEARCHING)
    notes = db.Column(db.Text, nullable=True)
    last_reviewed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="saved_areas")
    region = db.relationship("Region", back_populates="saved_areas")


class AreaSnapshot(db.Model):
    """Versioned, evidence-backed output of the deterministic area scorecard."""

    __tablename__ = "area_snapshots"
    __table_args__ = (db.UniqueConstraint("region_id", "as_of_date", "scoring_version", name="uq_area_snapshot_run"),)

    id = db.Column(db.Integer, primary_key=True)
    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False, index=True)
    as_of_date = db.Column(db.Date, nullable=False)
    scoring_version = db.Column(db.String(32), nullable=False)
    opportunity_score = db.Column(db.Float, nullable=False)
    confidence_score = db.Column(db.Float, nullable=False)
    growth_score = db.Column(db.Float, nullable=True)
    rental_demand_score = db.Column(db.Float, nullable=True)
    affordability_score = db.Column(db.Float, nullable=True)
    risk_score = db.Column(db.Float, nullable=True)
    recommendation = db.Column(db.Enum(AreaRecommendation, values_callable=lambda c: [v.value for v in c]), nullable=False)
    freshness_days = db.Column(db.Integer, nullable=False)
    missing_inputs = db.Column(db.JSON, nullable=False, default=list)
    evidence = db.Column(db.JSON, nullable=False, default=list)
    inputs = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    region = db.relationship("Region", back_populates="area_snapshots")
    briefs = db.relationship("AreaBrief", back_populates="snapshot", cascade="all, delete-orphan")


class AreaBrief(db.Model):
    __tablename__ = "area_briefs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    snapshot_id = db.Column(db.Integer, db.ForeignKey("area_snapshots.id"), nullable=False, index=True)
    provider = db.Column(db.String(64), nullable=False)
    model = db.Column(db.String(128), nullable=False)
    prompt_inputs = db.Column(db.JSON, nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    snapshot = db.relationship("AreaSnapshot", back_populates="briefs")
    user = db.relationship("User", back_populates="area_briefs")
