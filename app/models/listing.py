"""A specific home the user is manually tracking as a potential purchase."""

from app.extensions import db


class Listing(db.Model):
    """A candidate property, entered by hand (no MLS integration is in scope).

    Linking to a Region is optional (`region_id` nullable) since the user may want to save a
    listing before it's clear which county/metro it should roll up under, or in an area with
    no matching Zillow region.
    """

    __tablename__ = "listings"

    id = db.Column(db.Integer, primary_key=True)

    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=True)
    region = db.relationship("Region", back_populates="listings")

    address_line1 = db.Column(db.String(255), nullable=False)
    address_line2 = db.Column(db.String(255))
    city = db.Column(db.String(120), nullable=False)
    state = db.Column(db.String(2), nullable=False)
    postal_code = db.Column(db.String(10))

    list_price = db.Column(db.Numeric(12, 2), nullable=False)

    property_type = db.Column(db.String(64))
    bedrooms = db.Column(db.Integer)
    bathrooms = db.Column(db.Float)
    square_feet = db.Column(db.Integer)
    year_built = db.Column(db.Integer)

    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime, server_default=db.func.now(), onupdate=db.func.now(), nullable=False
    )

    loan_scenarios = db.relationship(
        "LoanScenario", back_populates="listing", cascade="all, delete-orphan",
        order_by="LoanScenario.created_at",
    )

    @property
    def full_address(self) -> str:
        line2 = f" {self.address_line2}" if self.address_line2 else ""
        return f"{self.address_line1}{line2}, {self.city}, {self.state} {self.postal_code or ''}".strip()

    def __repr__(self) -> str:
        return f"<Listing {self.full_address!r} ${self.list_price}>"
