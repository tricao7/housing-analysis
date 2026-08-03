"""Authentication and identity models for private investor workspaces."""

from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=True)
    display_name = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    identities = db.relationship("OAuthIdentity", back_populates="user", cascade="all, delete-orphan")
    saved_areas = db.relationship("SavedArea", back_populates="user", cascade="all, delete-orphan")
    listings = db.relationship("Listing", back_populates="user", cascade="all, delete-orphan")
    rental_comparables = db.relationship(
        "RentalComparable", back_populates="user", cascade="all, delete-orphan"
    )
    listing_decisions = db.relationship("ListingDecision", back_populates="user", cascade="all, delete-orphan")
    lenders = db.relationship("Lender", back_populates="user", cascade="all, delete-orphan")
    buy_boxes = db.relationship("BuyBox", back_populates="user", cascade="all, delete-orphan")
    client_matters = db.relationship(
        "ClientMatter", back_populates="user", cascade="all, delete-orphan"
    )
    action_items = db.relationship("ActionItem", back_populates="user", cascade="all, delete-orphan")
    area_briefs = db.relationship("AreaBrief", back_populates="user", cascade="all, delete-orphan")
    listing_comparison_records = db.relationship(
        "ListingComparisonRecord", back_populates="user", cascade="all, delete-orphan"
    )
    rent_comp_policy = db.relationship(
        "RentCompPolicy", back_populates="user", cascade="all, delete-orphan", uselist=False
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class OAuthIdentity(db.Model):
    __tablename__ = "oauth_identities"
    __table_args__ = (db.UniqueConstraint("provider", "provider_user_id", name="uq_oauth_identity"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    provider = db.Column(db.String(32), nullable=False)
    provider_user_id = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="identities")
