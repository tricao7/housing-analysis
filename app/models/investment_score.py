"""Persisted output of the investment-scoring ML model for a region."""

import enum

from app.extensions import db


class InvestmentLabel(str, enum.Enum):
    GOOD = "good"
    NEUTRAL = "neutral"
    CAUTION = "caution"


class InvestmentScore(db.Model):
    """One model run's verdict on one region as of one date.

    Scores are written by the `flask score-regions` CLI command (see app/services/scoring.py),
    not computed live on page load -- that keeps region pages fast and makes it possible to
    look back at how a region's score evolved over time.
    """

    __tablename__ = "investment_scores"
    __table_args__ = (
        db.UniqueConstraint(
            "region_id", "as_of_date", "model_version", name="uq_investment_score_run"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    region_id = db.Column(db.Integer, db.ForeignKey("regions.id"), nullable=False)
    region = db.relationship("Region", back_populates="investment_scores")

    as_of_date = db.Column(db.Date, nullable=False)

    # Model's raw predicted 12-month forward home-price appreciation, e.g. 0.032 = +3.2%.
    predicted_appreciation_12mo = db.Column(db.Float, nullable=False)

    # 0-100 score derived from the prediction (see scoring.py for the mapping) and the
    # Good/Neutral/Caution label derived from that score, for quick scanning in the UI.
    score = db.Column(db.Float, nullable=False)
    label = db.Column(
        db.Enum(InvestmentLabel, values_callable=lambda enum_cls: [e.value for e in enum_cls]),
        nullable=False,
    )

    # Feature-importance-derived explanation, e.g.
    # [{"feature": "trailing_12mo_appreciation", "contribution": 0.41}, ...]
    # Persisted alongside the score so region pages don't need the model loaded to explain it.
    top_factors = db.Column(db.JSON, nullable=False, default=list)

    # Identifies which trained model artifact produced this row (see app/ml/train.py),
    # so old scores remain interpretable even after the model is retrained.
    model_version = db.Column(db.String(64), nullable=False)

    created_at = db.Column(db.DateTime, server_default=db.func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<InvestmentScore region={self.region_id} {self.as_of_date} score={self.score}>"
