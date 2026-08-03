"""Private, dated post-decision property outcome coverage."""

from decimal import Decimal

import pytest


def test_listing_outcome_capture_compares_only_verified_values_with_an_immutable_decision_baseline():
    from app import create_app
    from app.extensions import db
    from app.models import Listing, ListingDecision, ListingDecisionStatus, User
    from app.services.listing_outcomes import summarize_listing_outcome
    from app.services.workspace_export import export_workspace

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="outcome-agent@example.com")
        other = User(email="outcome-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = Listing(
            user_id=agent.id,
            address_line1="88 Outcome Way",
            city="San Diego",
            state="CA",
            list_price=Decimal("700000"),
        )
        db.session.add(listing)
        db.session.flush()
        db.session.add(
            ListingDecision(
                user_id=agent.id,
                listing_id=listing.id,
                status=ListingDecisionStatus.PURSUING,
                buy_box_snapshot={"selected": False},
                underwriting_snapshot={"estimated_monthly_rent": 4500},
            )
        )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        incomplete = client.post(
            f"/listings/{listing.id}/outcome", data={"actual_sale_price": "720000"}
        )
        assert incomplete.status_code == 200
        assert b"Record actual sale price and sale date together." in incomplete.data

        saved = client.post(
            f"/listings/{listing.id}/outcome",
            data={
                "actual_sale_price": "720000",
                "actual_sold_on": "2026-08-01",
                "achieved_monthly_rent": "4650",
                "achieved_rent_observed_on": "2026-08-02",
                "outcome_notes": "Verified closing statement and signed lease abstraction.",
            },
        )
        assert saved.status_code == 302
        db.session.refresh(listing)
        summary = summarize_listing_outcome(listing)
        assert summary.actual_sale_price == Decimal("720000")
        assert summary.sale_price_delta == Decimal("20000.00")
        assert summary.sale_price_delta_pct == Decimal("2.86")
        assert summary.decision_monthly_rent == Decimal("4500")
        assert summary.achieved_rent_delta == Decimal("150.00")
        assert summary.achieved_rent_delta_pct == Decimal("3.33")

        detail = client.get(f"/listings/{listing.id}")
        assert detail.status_code == 200
        assert b"OUTCOME REVIEW" in detail.data
        assert b"Verified closing statement" in detail.data
        assert b"$+150" in detail.data
        report = client.get(f"/listings/{listing.id}/report")
        assert report.status_code == 200
        assert b"Later verified outcome" in report.data
        exported = export_workspace(agent)
        assert exported["listings"][0]["achieved_monthly_rent"] == Decimal("4650")
        assert exported["listings"][0]["outcome_notes"].startswith("Verified closing")

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(other)
            from app.blueprints.listings.routes import record_outcome

            with pytest.raises(NotFound):
                record_outcome(listing.id)
        db.drop_all()


def test_listing_form_requires_actual_sale_price_and_date_together():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="outcome-form-agent@example.com")
        db.session.add(agent)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        response = client.post(
            "/listings/new",
            data={
                "address_line1": "99 Validation Road",
                "city": "San Diego",
                "state": "CA",
                "list_price": "500000",
                "actual_sale_price": "510000",
            },
        )
        assert response.status_code == 200
        assert b"Record actual sale price and sale date together." in response.data
        db.drop_all()
