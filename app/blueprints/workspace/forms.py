from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    FloatField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, NumberRange, Optional

from app.extensions import db
from app.models import (
    ActionItemPriority,
    ActionItemStatus,
    ClientMatter,
    ClientMatterStage,
    Listing,
    SavedAreaStatus,
)


class SavedAreaForm(FlaskForm):
    status = SelectField("Research status", choices=[(s.value, s.value.capitalize()) for s in SavedAreaStatus])
    notes = TextAreaField("Decision notes", validators=[Optional(), Length(max=5000)])


class BuyBoxForm(FlaskForm):
    name = StringField("Buy-box name", validators=[DataRequired(), Length(max=120)])
    target_state = StringField("Target state (optional)", validators=[Optional(), Length(min=2, max=2)])
    target_city = StringField("Target city (optional)", validators=[Optional(), Length(max=120)])
    property_types = StringField("Accepted property types", validators=[Optional(), Length(max=500)])
    min_price = DecimalField("Minimum purchase price ($)", validators=[Optional(), NumberRange(min=0)])
    max_price = DecimalField("Maximum purchase price ($)", validators=[Optional(), NumberRange(min=0)])
    min_bedrooms = IntegerField("Minimum bedrooms", validators=[Optional(), NumberRange(min=0)])
    min_bathrooms = FloatField("Minimum bathrooms", validators=[Optional(), NumberRange(min=0)])
    min_square_feet = IntegerField("Minimum square feet", validators=[Optional(), NumberRange(min=0)])
    min_year_built = IntegerField("Minimum year built", validators=[Optional(), NumberRange(min=1700, max=2100)])
    down_payment_pct = FloatField("Underwriting down payment (%)", validators=[DataRequired(), NumberRange(min=0, max=100)], default=25.0)
    interest_rate_pct = FloatField("Underwriting interest rate (%)", validators=[DataRequired(), NumberRange(min=0, max=30)], default=7.0)
    loan_term_years = IntegerField("Underwriting loan term (years)", validators=[DataRequired(), NumberRange(min=1, max=50)], default=30)
    vacancy_rate_pct = FloatField("Vacancy allowance (%)", validators=[DataRequired(), NumberRange(min=0, max=100)], default=5.0)
    min_monthly_cash_flow = DecimalField("Minimum projected monthly cash flow ($)", validators=[Optional()])

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        if self.min_price.data is not None and self.max_price.data is not None and self.min_price.data > self.max_price.data:
            self.max_price.errors.append("Maximum price must be greater than or equal to minimum price.")
            valid = False
        return valid

    def property_type_values(self) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in (self.property_types.data or "").split(",") if value.strip()))


class ClientMatterForm(FlaskForm):
    display_name = StringField("Client or matter label", validators=[DataRequired(), Length(max=120)])
    stage = SelectField(
        "Working stage",
        choices=[(stage.value, stage.value.capitalize()) for stage in ClientMatterStage],
        validators=[DataRequired()],
    )
    notes = TextAreaField("Private matter notes", validators=[Optional(), Length(max=5000)])


class ActionItemForm(FlaskForm):
    title = StringField("Action item", validators=[DataRequired(), Length(max=255)])
    due_on = DateField("Due date", validators=[DataRequired()])
    priority = SelectField(
        "Priority",
        choices=[(priority.value, priority.value.capitalize()) for priority in ActionItemPriority],
        validators=[DataRequired()],
    )
    status = SelectField(
        "Status",
        choices=[(status.value, status.value.capitalize()) for status in ActionItemStatus],
        validators=[DataRequired()],
    )
    client_matter_id = SelectField("Client matter (optional)", coerce=int, validators=[Optional()])
    listing_id = SelectField("Listing (optional)", coerce=int, validators=[Optional()])
    notes = TextAreaField("Private notes", validators=[Optional(), Length(max=5000)])

    def __init__(self, user_id: int, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.client_matter_id.choices = [(0, "— none —")] + [
            (matter.id, matter.display_name)
            for matter in db.session.execute(
                db.select(ClientMatter)
                .where(ClientMatter.user_id == user_id)
                .order_by(ClientMatter.display_name)
            ).scalars()
        ]
        self.listing_id.choices = [(0, "— none —")] + [
            (listing.id, listing.full_address)
            for listing in db.session.execute(
                db.select(Listing)
                .where(Listing.user_id == user_id)
                .order_by(Listing.created_at.desc())
            ).scalars()
        ]

    def client_matter_id_or_none(self):
        return self.client_matter_id.data or None

    def listing_id_or_none(self):
        return self.listing_id.data or None


class ActionItemMutationForm(FlaskForm):
    """CSRF-only form for completing, reopening, or deleting a private action item."""


class DeleteAccountForm(FlaskForm):
    confirmation = StringField("Type DELETE to permanently remove this workspace", validators=[DataRequired(), Length(max=20)])
    current_password = PasswordField("Current password (required for password-based accounts)", validators=[Optional(), Length(max=256)])

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        if self.confirmation.data != "DELETE":
            self.confirmation.errors.append("Type DELETE exactly to confirm this irreversible action.")
            valid = False
        return valid


class RentCompPolicyForm(FlaskForm):
    """Agent-owned matching standards; bounds prevent a deceptively weak default policy."""

    min_matching_comps = IntegerField(
        "Minimum matching comparables", validators=[DataRequired(), NumberRange(min=3, max=12)], default=3
    )
    max_age_days = IntegerField(
        "Maximum observation age (days)", validators=[DataRequired(), NumberRange(min=7, max=365)], default=180
    )
    max_square_feet_variance_pct = FloatField(
        "Maximum square-footage variance (%)", validators=[DataRequired(), NumberRange(min=1, max=100)], default=25.0
    )
    max_bathroom_variance = FloatField(
        "Maximum bathroom difference", validators=[DataRequired(), NumberRange(min=0, max=5)], default=0.5
    )
    require_same_property_type = BooleanField("Require the same property type", default=True)
    require_same_bedrooms = BooleanField("Require the same bedroom count", default=True)
