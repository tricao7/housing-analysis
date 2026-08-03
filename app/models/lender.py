"""Lenders and the loan scenarios the user builds to compare their quotes."""

from app.extensions import db


class Lender(db.Model):
    """A mortgage lender the user is getting quotes from. Free-text, manually entered."""

    __tablename__ = "lenders"
    __table_args__ = (db.UniqueConstraint("user_id", "name", name="uq_lender_user_name"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    user = db.relationship("User", back_populates="lenders")
    name = db.Column(db.String(255), nullable=False)
    notes = db.Column(db.Text)

    loan_scenarios = db.relationship("LoanScenario", back_populates="lender")

    def __repr__(self) -> str:
        return f"<Lender {self.name}>"


class LoanScenario(db.Model):
    """One lender's quote for one listing, as terms only -- never derived numbers.

    Monthly payment, total interest, and effective APR are always computed on the fly by
    app/services/mortgage.py from these terms, rather than stored here, so there's no risk
    of a stale/derived value drifting out of sync with the inputs that produced it.
    """

    __tablename__ = "loan_scenarios"

    id = db.Column(db.Integer, primary_key=True)

    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False)
    listing = db.relationship("Listing", back_populates="loan_scenarios")

    lender_id = db.Column(db.Integer, db.ForeignKey("lenders.id"), nullable=True)
    lender = db.relationship("Lender", back_populates="loan_scenarios")

    label = db.Column(db.String(120), nullable=False)

    down_payment = db.Column(db.Numeric(12, 2), nullable=False)
    loan_term_years = db.Column(db.Integer, nullable=False, default=30)
    interest_rate_pct = db.Column(db.Float, nullable=False)  # annual rate, e.g. 6.75

    # Discount points paid upfront, in points (1 point = 1% of loan amount), and other
    # one-time lender/closing fees in dollars. Both optional -- default to zero cost.
    points = db.Column(db.Float, default=0)
    lender_fees = db.Column(db.Numeric(12, 2), default=0)

    # PMI is expressed as an annual percent of the loan amount. Only meaningful when
    # LTV > 80%; the mortgage service decides whether to apply it. No external PMI-rate
    # source is wired up, so this is a user-editable estimate with a sane default.
    pmi_rate_pct = db.Column(db.Float, default=0.5)

    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<LoanScenario {self.label!r} listing={self.listing_id} rate={self.interest_rate_pct}%>"
