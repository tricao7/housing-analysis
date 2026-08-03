"""WTForms definition for a single lender's loan quote on a listing."""

from flask_wtf import FlaskForm
from wtforms import DecimalField, FloatField, IntegerField, SelectField, StringField
from wtforms.validators import DataRequired, Length, NumberRange, Optional

from app.extensions import db
from app.models import Lender
from flask_login import current_user

NEW_LENDER_VALUE = 0


class LoanScenarioForm(FlaskForm):
    label = StringField("Scenario label", validators=[DataRequired(), Length(max=120)],
                         description="e.g. \"30yr fixed, no points\"")

    lender_id = SelectField("Lender", coerce=int, validators=[Optional()])
    new_lender_name = StringField("Or add a new lender", validators=[Optional(), Length(max=255)])

    down_payment = DecimalField("Down payment ($)", validators=[DataRequired(), NumberRange(min=0)])
    loan_term_years = IntegerField("Loan term (years)", default=30, validators=[DataRequired(), NumberRange(min=1, max=50)])
    interest_rate_pct = FloatField("Interest rate (%)", validators=[DataRequired(), NumberRange(min=0, max=30)])

    points = FloatField("Discount points", default=0, validators=[Optional(), NumberRange(min=0, max=10)])
    lender_fees = DecimalField("Lender/closing fees ($)", default=0, validators=[Optional(), NumberRange(min=0)])
    pmi_rate_pct = FloatField("PMI rate (% annual, if LTV > 80%)", default=0.5, validators=[Optional(), NumberRange(min=0, max=5)])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lender_id.choices = [(NEW_LENDER_VALUE, "— select or add below —")] + [
            (lender.id, lender.name) for lender in db.session.execute(
                db.select(Lender).where(Lender.user_id == current_user.id).order_by(Lender.name)
            ).scalars()
        ]

    def resolve_lender_id(self) -> int | None:
        """Returns the lender id to save, creating a new Lender row if the user typed one in."""
        if self.new_lender_name.data and self.new_lender_name.data.strip():
            name = self.new_lender_name.data.strip()
            existing = db.session.execute(
                db.select(Lender).where(
                    Lender.name == name, Lender.user_id == current_user.id
                )
            ).scalar_one_or_none()
            if existing:
                return existing.id
            lender = Lender(name=name, user_id=current_user.id)
            db.session.add(lender)
            db.session.flush()  # assigns lender.id without committing the outer transaction
            return lender.id
        return self.lender_id.data or None
