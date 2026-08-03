"""Regression tests for immutable, private property-decision records."""

from decimal import Decimal

import pytest


def _create_workspace_records():
    from app.models import BuyBox, Listing, User

    user = User(email="decision@example.com", display_name="Decision user")
    user.set_password("a-safe-password")
    other_user = User(email="other-decision@example.com", display_name="Other user")
    other_user.set_password("a-safe-password")
    listing = Listing(
        user=user,
        address_line1="100 Decision Way",
        city="San Diego",
        state="CA",
        list_price=Decimal("500000"),
        property_type="Duplex",
        bedrooms=3,
        bathrooms=2,
        square_feet=1500,
        year_built=1990,
        estimated_monthly_rent=Decimal("5000"),
        annual_property_tax=Decimal("6000"),
        annual_insurance=Decimal("1800"),
        monthly_hoa=Decimal("0"),
        monthly_maintenance=Decimal("250"),
    )
    buy_box = BuyBox(
        user=user,
        name="Duplex criteria",
        target_state="CA",
        property_types=["Duplex"],
        max_price=Decimal("600000"),
        down_payment_pct=25,
        interest_rate_pct=6,
        loan_term_years=30,
        vacancy_rate_pct=5,
        min_monthly_cash_flow=Decimal("100"),
    )
    return user, other_user, listing, buy_box


def test_decision_snapshots_remain_unchanged_after_listing_and_criteria_edits():
    from app import create_app
    from app.extensions import db
    from app.models import ListingDecisionStatus
    from app.services.decision_records import create_decision

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user, _, listing, buy_box = _create_workspace_records()
        db.session.add_all([user, listing, buy_box])
        db.session.commit()
        decision = create_decision(
            user=user,
            listing=listing,
            status=ListingDecisionStatus.OFFERED,
            notes="The price and cash flow meet the current criteria.",
            buy_box=buy_box,
        )
        db.session.add(decision)
        db.session.commit()
        original_snapshot = decision.underwriting_snapshot.copy()
        original_fit = decision.buy_box_snapshot["fit"].copy()

        listing.list_price = Decimal("900000")
        listing.estimated_monthly_rent = Decimal("1000")
        buy_box.max_price = Decimal("400000")
        db.session.commit()
        db.session.expire(decision)

        assert decision.underwriting_snapshot == original_snapshot
        assert decision.buy_box_snapshot["fit"] == original_fit
        assert decision.buy_box_snapshot["criteria"]["max_price"] == 600000
        assert decision.buy_box_snapshot["fit"]["underwriting"]["net_operating_income_annual"] == 46200
        assert len(decision.buy_box_snapshot["fit"]["stress_tests"]) == 3
        db.drop_all()


def test_decision_creation_and_detail_are_limited_to_the_listing_owner():
    from flask_login import login_user
    from werkzeug.exceptions import NotFound

    from app import create_app
    from app.blueprints.listings.routes import decision_detail, decision_report
    from app.extensions import db
    from app.models import ListingDecisionStatus
    from app.services.decision_records import create_decision

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user, other_user, listing, buy_box = _create_workspace_records()
        db.session.add_all([user, other_user, listing, buy_box])
        db.session.commit()
        decision = create_decision(
            user=user,
            listing=listing,
            status=ListingDecisionStatus.PASSED,
            notes="Inspection risk exceeded the return threshold.",
            buy_box=buy_box,
        )
        db.session.add(decision)
        db.session.commit()

        with app.test_request_context():
            login_user(other_user)
            with pytest.raises(NotFound):
                decision_detail(listing.id, decision.id)
            with pytest.raises(NotFound):
                decision_report(listing.id, decision.id)
        db.drop_all()


def test_decision_record_page_renders_the_saved_evidence():
    from app import create_app
    from app.extensions import db
    from app.models import ListingDecisionStatus
    from app.services.decision_records import create_decision

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user, _, listing, buy_box = _create_workspace_records()
        db.session.add_all([user, listing, buy_box])
        db.session.commit()
        decision = create_decision(
            user=user,
            listing=listing,
            status=ListingDecisionStatus.PURSUING,
            notes="Proceed after title review.",
            buy_box=buy_box,
        )
        db.session.add(decision)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        response = client.get(f"/listings/{listing.id}/decisions/{decision.id}")
        assert response.status_code == 200
        assert b"IMMUTABLE DECISION RECORD" in response.data
        assert b"Duplex criteria" in response.data
        report = client.get(f"/listings/{listing.id}/decisions/{decision.id}/report")
        assert report.status_code == 200
        assert b"IMMUTABLE PROPERTY DECISION REPORT" in report.data
        assert b"$500,000" in report.data
        listing.list_price = Decimal("999999")
        db.session.commit()
        immutable_report = client.get(f"/listings/{listing.id}/decisions/{decision.id}/report")
        assert b"$500,000" in immutable_report.data
        assert b"$999,999" not in immutable_report.data
        db.drop_all()
