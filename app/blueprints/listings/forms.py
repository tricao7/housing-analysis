"""WTForms definitions for creating/editing a Listing."""

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import DateField, DecimalField, IntegerField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, ValidationError
from urllib.parse import urlparse

from app.extensions import db
from app.models import BuyBox, ClientMatter, ListingDecisionStatus, Region


class ListingForm(FlaskForm):
    address_line1 = StringField("Address line 1", validators=[DataRequired(), Length(max=255)])
    address_line2 = StringField("Address line 2", validators=[Optional(), Length(max=255)])
    city = StringField("City", validators=[DataRequired(), Length(max=120)])
    state = StringField("State", validators=[DataRequired(), Length(min=2, max=2)])
    postal_code = StringField("ZIP", validators=[Optional(), Length(max=10)])

    list_price = DecimalField("List price ($)", validators=[DataRequired(), NumberRange(min=0)])
    listed_on = DateField("Listed on", validators=[Optional()])
    actual_sale_price = DecimalField("Actual sale price ($, optional)", validators=[Optional(), NumberRange(min=0)])
    actual_sold_on = DateField("Actual sale date", validators=[Optional()])

    region_id = SelectField("Linked market region", coerce=int, validators=[Optional()])
    client_matter_id = SelectField("Client matter (optional)", coerce=int, validators=[Optional()])

    property_type = StringField("Property type", validators=[Optional(), Length(max=64)])
    bedrooms = IntegerField("Bedrooms", validators=[Optional(), NumberRange(min=0)])
    bathrooms = DecimalField("Bathrooms", validators=[Optional(), NumberRange(min=0)])
    square_feet = IntegerField("Square feet", validators=[Optional(), NumberRange(min=0)])
    year_built = IntegerField("Year built", validators=[Optional(), NumberRange(min=1700, max=2100)])

    estimated_monthly_rent = DecimalField("Estimated monthly rent ($)", validators=[Optional(), NumberRange(min=0)])
    annual_property_tax = DecimalField("Annual property tax ($)", validators=[Optional(), NumberRange(min=0)])
    annual_insurance = DecimalField("Annual insurance ($)", validators=[Optional(), NumberRange(min=0)])
    monthly_hoa = DecimalField("Monthly HOA ($, enter 0 if none)", validators=[Optional(), NumberRange(min=0)])
    monthly_property_management = DecimalField("Monthly property management ($, enter 0 if self-managed)", validators=[Optional(), NumberRange(min=0)])
    monthly_utilities = DecimalField("Monthly owner-paid utilities ($, enter 0 if none)", validators=[Optional(), NumberRange(min=0)])
    monthly_maintenance = DecimalField("Monthly repairs and maintenance ($, enter 0 if none)", validators=[Optional(), NumberRange(min=0)])
    monthly_capital_reserve = DecimalField("Monthly capital-expenditure reserve ($, enter 0 if none)", validators=[Optional(), NumberRange(min=0)])
    monthly_turnover_reserve = DecimalField("Monthly turnover/leasing reserve ($, enter 0 if none)", validators=[Optional(), NumberRange(min=0)])

    notes = TextAreaField("Notes", validators=[Optional()])

    def __init__(self, *args, user_id: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        # Populated per-request (rather than at class-definition time) so the choice list
        # reflects whatever regions are currently in the database.
        choices = [(0, "— none —")] + [
            (r.id, f"{r.name} ({r.region_level.value})")
            for r in db.session.execute(
                db.select(Region).order_by(Region.region_level, Region.name)
            ).scalars()
        ]
        self.region_id.choices = choices
        self.client_matter_id.choices = [(0, "— none —")] + [
            (matter.id, f"{matter.display_name} ({matter.stage.value})")
            for matter in db.session.execute(
                db.select(ClientMatter)
                .where(ClientMatter.user_id == (user_id or -1))
                .order_by(ClientMatter.updated_at.desc())
            ).scalars()
        ]

    def region_id_or_none(self):
        return self.region_id.data or None

    def client_matter_id_or_none(self):
        return self.client_matter_id.data or None

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        if (self.actual_sale_price.data is None) != (self.actual_sold_on.data is None):
            message = "Record actual sale price and sale date together."
            self.actual_sale_price.errors.append(message)
            self.actual_sold_on.errors.append(message)
            valid = False
        return valid


class ListingDecisionForm(FlaskForm):
    status = SelectField(
        "Decision status",
        choices=[(status.value, status.value.replace("_", " ").capitalize()) for status in ListingDecisionStatus],
        validators=[DataRequired()],
    )
    buy_box_id = SelectField("Evidence buy box (optional)", coerce=int, validators=[Optional()])
    notes = TextAreaField("Decision rationale", validators=[Optional(), Length(max=5000)])

    def __init__(self, user_id: int, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.buy_box_id.choices = [(0, "— no buy box selected —")] + [
            (box.id, box.name)
            for box in db.session.execute(
                db.select(BuyBox)
                .where(BuyBox.user_id == user_id)
                .order_by(BuyBox.updated_at.desc())
            ).scalars()
        ]

    def buy_box_id_or_none(self):
        return self.buy_box_id.data or None


class ListingOutcomeForm(FlaskForm):
    """Private, property-level outcome evidence—not a tenant or client record."""

    actual_sale_price = DecimalField("Actual sale price ($)", validators=[Optional(), NumberRange(min=0)])
    actual_sold_on = DateField("Actual sale date", validators=[Optional()])
    achieved_monthly_rent = DecimalField("Verified achieved monthly rent ($)", validators=[Optional(), NumberRange(min=0)])
    achieved_rent_observed_on = DateField("Achieved-rent observation date", validators=[Optional()])
    outcome_notes = TextAreaField("Private outcome notes", validators=[Optional(), Length(max=5000)])

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        if (self.actual_sale_price.data is None) != (self.actual_sold_on.data is None):
            message = "Record actual sale price and sale date together."
            self.actual_sale_price.errors.append(message)
            self.actual_sold_on.errors.append(message)
            valid = False
        if (self.achieved_monthly_rent.data is None) != (self.achieved_rent_observed_on.data is None):
            message = "Record achieved rent and its observation date together."
            self.achieved_monthly_rent.errors.append(message)
            self.achieved_rent_observed_on.errors.append(message)
            valid = False
        if (
            self.actual_sale_price.data is None
            and self.achieved_monthly_rent.data is None
            and not (self.outcome_notes.data or "").strip()
        ):
            self.outcome_notes.errors.append("Record a sale outcome, achieved rent, or a private outcome note.")
            valid = False
        return valid


class ListingComparisonSaveForm(FlaskForm):
    name = StringField("Comparison name", validators=[DataRequired(), Length(max=120)])
    notes = TextAreaField("Private comparison notes", validators=[Optional(), Length(max=5000)])


class RentalComparableForm(FlaskForm):
    address_label = StringField("Comparable address or label", validators=[DataRequired(), Length(max=255)])
    city = StringField("City", validators=[DataRequired(), Length(max=120)])
    state = StringField("State", validators=[DataRequired(), Length(min=2, max=2)])
    postal_code = StringField("ZIP", validators=[Optional(), Length(max=10)])
    property_type = StringField("Property type", validators=[DataRequired(), Length(max=64)])
    bedrooms = IntegerField("Bedrooms", validators=[DataRequired(), NumberRange(min=0)])
    bathrooms = DecimalField("Bathrooms", validators=[Optional(), NumberRange(min=0)])
    square_feet = IntegerField("Square feet", validators=[DataRequired(), NumberRange(min=1)])
    monthly_rent = DecimalField("Observed monthly rent ($)", validators=[DataRequired(), NumberRange(min=0)])
    monthly_adjustment = DecimalField(
        "Manual monthly adjustment ($)", validators=[Optional(), NumberRange(min=-100000, max=100000)], default=0
    )
    adjustment_notes = TextAreaField("Adjustment rationale", validators=[Optional(), Length(max=5000)])
    observed_on = DateField("Observed / available date", validators=[DataRequired()])
    source_label = StringField("Source or collection method", validators=[DataRequired(), Length(max=120)])
    source_url = StringField("Source URL (optional)", validators=[Optional(), Length(max=2048)])
    notes = TextAreaField("Comp notes", validators=[Optional(), Length(max=5000)])

    def validate_source_url(self, field):
        if not field.data:
            return
        parsed = urlparse(field.data)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValidationError("Use a complete http:// or https:// source URL.")

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        adjustment = self.monthly_adjustment.data or 0
        observed_rent = self.monthly_rent.data
        if observed_rent is not None and observed_rent + adjustment <= 0:
            self.monthly_adjustment.errors.append("Observed rent plus adjustment must remain above $0.")
            valid = False
        if adjustment and not (self.adjustment_notes.data or "").strip():
            self.adjustment_notes.errors.append("Explain every non-zero manual adjustment.")
            valid = False
        return valid


class RentalComparableAdjustmentForm(FlaskForm):
    """A deliberate adjustment layer that never overwrites the recorded source rent."""

    monthly_adjustment = DecimalField(
        "Manual monthly adjustment ($)", validators=[Optional(), NumberRange(min=-100000, max=100000)], default=0
    )
    adjustment_notes = TextAreaField("Adjustment rationale", validators=[Optional(), Length(max=5000)])

    def __init__(self, observed_monthly_rent, *args, **kwargs):
        self._observed_monthly_rent = observed_monthly_rent
        super().__init__(*args, **kwargs)

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        adjustment = self.monthly_adjustment.data or 0
        if self._observed_monthly_rent + adjustment <= 0:
            self.monthly_adjustment.errors.append("Observed rent plus adjustment must remain above $0.")
            valid = False
        if adjustment and not (self.adjustment_notes.data or "").strip():
            self.adjustment_notes.errors.append("Explain every non-zero manual adjustment.")
            valid = False
        return valid


class RentCompApplyForm(FlaskForm):
    """CSRF-only form for applying a supported comparable-rent median."""


class PropertyDiligenceForm(FlaskForm):
    """CSRF-only form to add the private property-research checklist."""


class RentalComparableImportForm(FlaskForm):
    csv_file = FileField(
        "Rental comp CSV",
        validators=[FileRequired(), FileAllowed(["csv"], "Upload a .csv file.")],
    )
    default_source_label = StringField(
        "Default source or collection method",
        validators=[DataRequired(), Length(max=120)],
    )
