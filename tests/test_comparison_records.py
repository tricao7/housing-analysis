"""Immutable, private property-shortlist comparison record tests."""

from datetime import date, timedelta
from decimal import Decimal

import pytest


def _listing(user_id, address, price):
    from app.models import Listing

    return Listing(
        user_id=user_id,
        address_line1=address,
        city="San Diego",
        state="CA",
        postal_code="92101",
        list_price=Decimal(price),
        property_type="Duplex",
        bedrooms=3,
        bathrooms=2,
        square_feet=1500,
        estimated_monthly_rent=Decimal("5000"),
        annual_property_tax=Decimal("6000"),
        annual_insurance=Decimal("1800"),
        monthly_hoa=Decimal("0"),
        monthly_maintenance=Decimal("250"),
    )


def test_saved_comparison_is_private_immutable_printable_and_exported():
    from app import create_app
    from app.extensions import db
    from app.models import BuyBox, ListingComparisonRecord, RentalComparable, User
    from app.services.workspace_export import export_workspace

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="comparison-record-agent@example.com")
        other = User(email="comparison-record-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        first = _listing(agent.id, "101 Snapshot Avenue", "600000")
        second = _listing(agent.id, "202 Snapshot Avenue", "650000")
        private_other = _listing(other.id, "303 Private Avenue", "700000")
        db.session.add_all([first, second, private_other])
        db.session.flush()
        buy_box = BuyBox(
            user_id=agent.id,
            name="Snapshot buy box",
            property_types=["Duplex"],
            down_payment_pct=25,
            interest_rate_pct=6.5,
            loan_term_years=30,
            vacancy_rate_pct=5,
        )
        db.session.add(buy_box)
        db.session.flush()
        for listing in (first, second):
            for index, rent in enumerate((4900, 5000, 5100), start=1):
                db.session.add(
                    RentalComparable(
                        user_id=agent.id,
                        listing_id=listing.id,
                        address_label=f"{listing.id}-{index} Snapshot Comp",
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
        saved = client.post(
            "/listings/comparisons",
            data={
                "listing_ids": [str(first.id), str(second.id)],
                "buy_box_id": str(buy_box.id),
                "name": "August duplex shortlist",
                "notes": "Verify HOA disclosures before an offer.",
            },
            follow_redirects=False,
        )
        assert saved.status_code == 302
        record = db.session.scalar(db.select(ListingComparisonRecord).where(ListingComparisonRecord.user_id == agent.id))
        assert record.name == "August duplex shortlist"
        assert record.snapshot["version"] == "listing-comparison-v1"
        assert record.snapshot["buy_box"]["name"] == "Snapshot buy box"
        assert record.snapshot["listings"][0]["address"].startswith("101 Snapshot Avenue")
        assert record.snapshot["listings"][0]["rent_evidence"]["suggested_monthly_rent"] == 5000.0
        assert record.snapshot["listings"][0]["rent_evidence"]["records"][0]["source_label"] == "Agent verified"
        assert record.snapshot["listings"][0]["rent_evidence"]["evidence_quality_version"] == "rent-comp-evidence-v1"
        assert record.snapshot["listings"][0]["rent_evidence"]["matching_version"] == "rent-comp-matching-v1"
        assert record.snapshot["listings"][0]["rent_evidence"]["criteria"]["min_matching_comps"] == 3
        assert record.snapshot["listings"][0]["rent_evidence"]["evidence_quality_score"] == 69
        assert record.snapshot["listings"][0]["rent_evidence"]["records"][0]["eligibility"]["eligible"] is True

        first.list_price = Decimal("999999")
        first.rental_comparables[0].monthly_rent = Decimal("1")
        db.session.commit()
        detail = client.get(f"/listings/comparisons/{record.id}")
        assert detail.status_code == 200
        assert b"IMMUTABLE COMPARISON RECORD" in detail.data
        assert b"$600,000" in detail.data
        assert b"$999,999" not in detail.data
        assert b"Rent evidence quality" in detail.data
        assert b"Eligibility at capture" in detail.data
        assert b"69/100" in detail.data
        report = client.get(f"/listings/comparisons/{record.id}/report")
        assert report.status_code == 200
        assert b"IMMUTABLE PROPERTY COMPARISON REPORT" in report.data
        assert b"August duplex shortlist" in report.data
        assert b"Evidence quality" in report.data
        assert b"69/100" in report.data
        records_page = client.get("/listings/comparisons")
        assert records_page.status_code == 200
        assert b"August duplex shortlist" in records_page.data

        exported = export_workspace(agent)
        assert exported["comparison_records"][0]["name"] == "August duplex shortlist"
        assert exported["comparison_records"][0]["snapshot"] == record.snapshot

        assert client.post(f"/listings/comparisons/{record.id}/delete").status_code == 302
        assert db.session.get(ListingComparisonRecord, record.id) is None

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context(f"/listings/comparisons/{record.id}"):
            login_user(other)
            from app.blueprints.listings.routes import comparison_detail, save_comparison

            with pytest.raises(NotFound):
                comparison_detail(record.id)
        with app.test_request_context(
            "/listings/comparisons",
            method="POST",
            data={"listing_ids": [str(first.id), str(private_other.id)], "name": "Unauthorized shortlist"},
        ):
            login_user(agent)
            with pytest.raises(NotFound):
                save_comparison()
        db.drop_all()


def test_saved_comparison_requires_a_name_and_at_least_two_private_listings():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="comparison-record-validation@example.com")
        db.session.add(agent)
        db.session.flush()
        listing = _listing(agent.id, "404 Validation Avenue", "600000")
        second_listing = _listing(agent.id, "405 Validation Avenue", "650000")
        db.session.add_all([listing, second_listing])
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        one_listing = client.post("/listings/comparisons", data={"listing_ids": str(listing.id), "name": "One"})
        assert one_listing.status_code == 302
        no_name = client.post(
            "/listings/comparisons", data={"listing_ids": [str(listing.id), str(second_listing.id)]}
        )
        assert no_name.status_code == 302
        db.drop_all()
