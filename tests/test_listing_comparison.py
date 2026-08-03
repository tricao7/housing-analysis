"""Owner-scoped, evidence-first candidate property comparison tests."""

from datetime import date, timedelta
from decimal import Decimal

import pytest


def _listing(user_id, address, price, **overrides):
    from app.models import Listing

    values = {
        "user_id": user_id,
        "address_line1": address,
        "city": "San Diego",
        "state": "CA",
        "postal_code": "92101",
        "list_price": Decimal(price),
        "property_type": "Duplex",
        "bedrooms": 3,
        "bathrooms": 2,
        "square_feet": 1500,
        "estimated_monthly_rent": Decimal("5000"),
        "annual_property_tax": Decimal("6000"),
        "annual_insurance": Decimal("1800"),
        "monthly_hoa": Decimal("0"),
        "monthly_maintenance": Decimal("250"),
    }
    values.update(overrides)
    return Listing(**values)


def test_listing_comparison_is_private_and_applies_one_buy_box_and_comp_standard_to_each_candidate():
    from app import create_app
    from app.extensions import db
    from app.models import BuyBox, RentalComparable, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="compare-agent@example.com")
        other = User(email="compare-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        first = _listing(agent.id, "11 Comparison Ave", "600000")
        second = _listing(agent.id, "22 Comparison Ave", "650000", annual_insurance=None)
        private_other = _listing(other.id, "33 Private Comparison Ave", "700000")
        db.session.add_all([first, second, private_other])
        db.session.flush()
        buy_box = BuyBox(
            user_id=agent.id,
            name="Comparison criteria",
            target_state="CA",
            target_city="San Diego",
            property_types=["Duplex"],
            max_price=Decimal("625000"),
            down_payment_pct=25,
            interest_rate_pct=6.5,
            loan_term_years=30,
            vacancy_rate_pct=5,
            min_monthly_cash_flow=Decimal("0"),
        )
        private_buy_box = BuyBox(
            user_id=other.id,
            name="Private criteria",
            down_payment_pct=25,
            interest_rate_pct=6.5,
            loan_term_years=30,
            vacancy_rate_pct=5,
        )
        db.session.add_all([buy_box, private_buy_box])
        db.session.flush()
        for listing in (first, second):
            for index, rent in enumerate((4800, 5000, 5200), start=1):
                db.session.add(
                    RentalComparable(
                        listing_id=listing.id,
                        user_id=agent.id,
                        address_label=f"{listing.id}-{index} Comp",
                        city="San Diego",
                        state="CA",
                        property_type="Duplex",
                        bedrooms=3,
                        bathrooms=2,
                        square_feet=1500,
                        monthly_rent=Decimal(rent),
                        observed_on=date.today() - timedelta(days=index),
                        source_label="Agent verified",
                    )
                )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        index = client.get("/listings/")
        assert index.status_code == 200
        assert b"Choose 2" in index.data
        comparison = client.get(
            f"/listings/compare?listing_ids={first.id}&listing_ids={second.id}&buy_box_id={buy_box.id}"
        )
        assert comparison.status_code == 200
        assert b"PRIVATE CANDIDATE COMPARISON" in comparison.data
        assert b"11 Comparison Ave" in comparison.data
        assert b"22 Comparison Ave" in comparison.data
        assert b"33 Private Comparison Ave" not in comparison.data
        assert b"Comparison criteria" in comparison.data
        assert b"Does not fit" in comparison.data
        assert b"Withheld: missing inputs" in comparison.data
        assert b"3 recent matching comps" in comparison.data

        one_candidate = client.get(f"/listings/compare?listing_ids={first.id}", follow_redirects=True)
        assert one_candidate.status_code == 200
        assert b"Select at least two private listings to compare." in one_candidate.data

        assert client.get(f"/listings/compare?listing_ids={first.id}&listing_ids={private_other.id}").status_code == 404
        assert client.get(
            f"/listings/compare?listing_ids={first.id}&listing_ids={second.id}&buy_box_id={private_buy_box.id}"
        ).status_code == 404

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context(f"/listings/compare?listing_ids={first.id}&listing_ids={private_other.id}"):
            login_user(agent)
            from app.blueprints.listings.routes import compare

            with pytest.raises(NotFound):
                compare()
        db.drop_all()


def test_listing_comparison_service_preserves_selected_order_and_withholds_price_per_square_foot_when_unknown():
    from app.services.listing_comparison import build_listing_comparisons

    first = _listing(1, "First Candidate", "500000", square_feet=None)
    second = _listing(1, "Second Candidate", "600000", square_feet=1200)
    comparisons = build_listing_comparisons([second, first])

    assert [comparison.listing.address_line1 for comparison in comparisons] == ["Second Candidate", "First Candidate"]
    assert comparisons[0].price_per_square_foot == Decimal("500.00")
    assert comparisons[1].price_per_square_foot is None
