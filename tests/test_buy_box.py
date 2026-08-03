"""Tests for private buy-box criteria and conservative listing-fit evaluation."""

from decimal import Decimal

import pytest


def _listing(**overrides):
    from app.models import Listing

    values = {
        "user_id": 1,
        "address_line1": "123 Test St",
        "city": "San Diego",
        "state": "CA",
        "list_price": Decimal("500000"),
        "property_type": "Duplex",
        "bedrooms": 3,
        "bathrooms": 2,
        "square_feet": 1500,
        "year_built": 1990,
        "estimated_monthly_rent": Decimal("5000"),
        "annual_property_tax": Decimal("6000"),
        "annual_insurance": Decimal("1800"),
        "monthly_hoa": Decimal("0"),
        "monthly_maintenance": Decimal("250"),
    }
    values.update(overrides)
    return Listing(**values)


def _buy_box(**overrides):
    from app.models import BuyBox

    values = {
        "user_id": 1,
        "name": "San Diego duplexes",
        "target_state": "CA",
        "target_city": "San Diego",
        "property_types": ["Duplex"],
        "min_price": Decimal("400000"),
        "max_price": Decimal("600000"),
        "min_bedrooms": 2,
        "min_bathrooms": 1.5,
        "min_square_feet": 1200,
        "min_year_built": 1980,
        "down_payment_pct": 25,
        "interest_rate_pct": 6,
        "loan_term_years": 30,
        "vacancy_rate_pct": 5,
        "min_monthly_cash_flow": Decimal("100"),
    }
    values.update(overrides)
    return BuyBox(**values)


def test_buy_box_fit_requires_complete_operating_inputs_before_projecting_cash_flow():
    from app.services.buy_box import FitStatus, evaluate_listing

    listing = _listing(annual_insurance=None)
    fit = evaluate_listing(listing, _buy_box())

    assert fit.status == FitStatus.NEEDS_REVIEW
    assert fit.monthly_cash_flow is None
    cash_flow_check = next(check for check in fit.checks if check["label"] == "Projected monthly cash flow")
    assert cash_flow_check["outcome"] == "missing"
    assert "annual insurance" in cash_flow_check["target"]


def test_buy_box_fit_rejects_failed_criteria_even_if_other_criteria_match():
    from app.services.buy_box import FitStatus, evaluate_listing

    fit = evaluate_listing(_listing(list_price=Decimal("800000")), _buy_box())

    assert fit.status == FitStatus.DOES_NOT_FIT
    price_check = next(check for check in fit.checks if check["label"] == "Purchase price")
    assert price_check["outcome"] == "fail"


def test_buy_box_fit_calculates_a_reproducible_cash_flow_when_all_inputs_are_present():
    from app.services.buy_box import FitStatus, evaluate_listing

    fit = evaluate_listing(_listing(), _buy_box())

    assert fit.status == FitStatus.STRONG_FIT
    assert fit.score == 100
    assert fit.monthly_cash_flow is not None
    assert any(check["label"] == "Projected monthly cash flow" and check["outcome"] == "pass" for check in fit.checks)


def test_rental_underwriting_reports_noi_cap_rate_dscr_and_cash_on_cash_only_with_complete_inputs():
    from app.services.rental_underwriting import underwrite

    result, missing = underwrite(_listing(), _buy_box())

    assert not missing
    assert result is not None
    assert result.net_operating_income_annual == pytest.approx(46200)
    assert result.cap_rate_pct == pytest.approx(9.24)
    assert result.dscr is not None and result.dscr > 1
    assert result.cash_on_cash_return_pct is not None and result.cash_on_cash_return_pct > 0
    assert result.monthly_cash_flow == pytest.approx(result.annual_cash_flow / 12)


def test_rental_underwriting_withholds_every_return_metric_when_an_operating_cost_is_unknown():
    from app.services.rental_underwriting import underwrite

    result, missing = underwrite(_listing(monthly_maintenance=None), _buy_box())

    assert result is None
    assert missing == ["monthly maintenance"]


def test_rental_stress_tests_are_monotonic_under_documented_downside_assumptions():
    from app.services.rental_underwriting import stress_test

    tests, missing = stress_test(_listing(), _buy_box())

    assert not missing
    assert [test.name for test in tests] == ["Base", "Downside", "Severe"]
    assert tests[1].underwriting.monthly_cash_flow < tests[0].underwriting.monthly_cash_flow
    assert tests[2].underwriting.monthly_cash_flow < tests[1].underwriting.monthly_cash_flow
    assert tests[2].underwriting.dscr < tests[1].underwriting.dscr < tests[0].underwriting.dscr


def test_rental_stress_tests_are_withheld_when_base_underwriting_is_incomplete():
    from app.services.rental_underwriting import stress_test

    tests, missing = stress_test(_listing(annual_property_tax=None), _buy_box())

    assert tests == []
    assert missing == ["annual property tax"]


def test_buy_boxes_are_private_and_created_through_the_authenticated_workflow():
    from app import create_app
    from app.extensions import db
    from app.models import BuyBox, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        first_user = User(email="first@example.com", display_name="First")
        first_user.set_password("a-safe-password")
        second_user = User(email="second@example.com", display_name="Second")
        second_user.set_password("a-safe-password")
        db.session.add_all([first_user, second_user])
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(first_user.id)
            session["_fresh"] = True
        response = client.post(
            "/workspace/buy-boxes/new",
            data={
                "name": "My criteria",
                "target_state": "ca",
                "property_types": "Duplex, Single Family, Duplex",
                "down_payment_pct": "25",
                "interest_rate_pct": "6.5",
                "loan_term_years": "30",
                "vacancy_rate_pct": "5",
                "min_monthly_cash_flow": "200",
            },
            follow_redirects=False,
        )
        box = db.session.scalar(db.select(BuyBox).where(BuyBox.user_id == first_user.id))
        assert response.status_code == 302
        assert box.target_state == "CA"
        assert box.property_types == ["Duplex", "Single Family"]
        listing = _listing(user_id=first_user.id)
        db.session.add(listing)
        db.session.commit()
        listing_page = client.get(f"/listings/{listing.id}")
        assert listing_page.status_code == 200
        assert b"BUY-BOX FIT" in listing_page.data
        assert b"My criteria" in listing_page.data
        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(second_user)
            from app.blueprints.workspace.routes import edit_buy_box

            with pytest.raises(NotFound):
                edit_buy_box(box.id)
        db.drop_all()
