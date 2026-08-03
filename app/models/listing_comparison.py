"""Immutable, user-owned shortlist comparison records."""

from datetime import datetime

from app.extensions import db


class ListingComparisonRecord(db.Model):
    """A point-in-time, private capture of a selected property comparison."""

    __tablename__ = "listing_comparison_records"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    snapshot = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", back_populates="listing_comparison_records")
