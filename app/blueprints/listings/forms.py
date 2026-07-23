"""WTForms definitions for creating/editing a Listing."""

from flask_wtf import FlaskForm
from wtforms import DecimalField, IntegerField, SelectField, StringField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional

from app.extensions import db
from app.models import Region


class ListingForm(FlaskForm):
    address_line1 = StringField("Address line 1", validators=[DataRequired(), Length(max=255)])
    address_line2 = StringField("Address line 2", validators=[Optional(), Length(max=255)])
    city = StringField("City", validators=[DataRequired(), Length(max=120)])
    state = StringField("State", validators=[DataRequired(), Length(min=2, max=2)])
    postal_code = StringField("ZIP", validators=[Optional(), Length(max=10)])

    list_price = DecimalField("List price ($)", validators=[DataRequired(), NumberRange(min=0)])

    region_id = SelectField("Linked market region", coerce=int, validators=[Optional()])

    property_type = StringField("Property type", validators=[Optional(), Length(max=64)])
    bedrooms = IntegerField("Bedrooms", validators=[Optional(), NumberRange(min=0)])
    bathrooms = DecimalField("Bathrooms", validators=[Optional(), NumberRange(min=0)])
    square_feet = IntegerField("Square feet", validators=[Optional(), NumberRange(min=0)])
    year_built = IntegerField("Year built", validators=[Optional(), NumberRange(min=1700, max=2100)])

    notes = TextAreaField("Notes", validators=[Optional()])

    def __init__(self, *args, **kwargs):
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

    def region_id_or_none(self):
        return self.region_id.data or None
