"""Tests for private, explicit rental-comparable matching standards."""

from datetime import date, timedelta
from decimal import Decimal


def _listing(user_id):
    from app.models import Listing

    return Listing(
        user_id=user_id,
        address_line1="100 Policy Ave",
        city="San Diego",
        state="CA",
        list_price=Decimal("850000"),
        property_type="Single Family",
        bedrooms=3,
        bathrooms=2,
        square_feet=1500,
    )


def _comp(user_id, listing_id, index, observed_on):
    from app.models import RentalComparable

    return RentalComparable(
        user_id=user_id,
        listing_id=listing_id,
        address_label=f"{index} Policy Comp",
        city="San Diego",
        state="CA",
        property_type="Single Family",
        bedrooms=3,
        bathrooms=2,
        square_feet=1500,
        monthly_rent=Decimal("4200"),
        observed_on=observed_on,
        source_label="Verified MLS export",
    )


def test_agent_comp_policy_is_private_changes_live_matching_and_is_frozen_in_decisions():
    from app import create_app
    from app.extensions import db
    from app.models import ListingDecisionStatus, RentCompPolicy, User
    from app.services.decision_records import create_decision
    from app.services.rent_comps import criteria_from_policy, summarize_rent_comps

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="policy-agent@example.com")
        other = User(email="policy-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = _listing(agent.id)
        db.session.add(listing)
        db.session.flush()
        today = date.today()
        db.session.add_all(
            [
                _comp(agent.id, listing.id, 1, today - timedelta(days=1)),
                _comp(agent.id, listing.id, 2, today - timedelta(days=2)),
                _comp(agent.id, listing.id, 3, today - timedelta(days=45)),
                _comp(agent.id, listing.id, 4, today - timedelta(days=46)),
            ]
        )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        settings = client.get("/workspace/settings")
        assert settings.status_code == 200
        assert b"Rental-comparable matching policy" in settings.data
        saved = client.post(
            "/workspace/settings",
            data={
                "min_matching_comps": "4",
                "max_age_days": "30",
                "max_square_feet_variance_pct": "20",
                "max_bathroom_variance": "0.5",
                "require_same_property_type": "y",
                "require_same_bedrooms": "y",
            },
        )
        assert saved.status_code == 302
        policy = db.session.scalar(db.select(RentCompPolicy).where(RentCompPolicy.user_id == agent.id))
        assert policy.min_matching_comps == 4
        assert policy.max_age_days == 30
        assert db.session.scalar(db.select(RentCompPolicy).where(RentCompPolicy.user_id == other.id)) is None

        live = summarize_rent_comps(listing, as_of=today, criteria=criteria_from_policy(policy))
        assert live.matched_count == 2
        assert live.suggested_monthly_rent is None
        assert "Need 4 recent matching comparables" in live.reason
        listing_page = client.get(f"/listings/{listing.id}")
        assert listing_page.status_code == 200
        assert b"at least 4 comparables observed in the last 30 days" in listing_page.data

        decision = create_decision(
            user=agent,
            listing=listing,
            status=ListingDecisionStatus.RESEARCHING,
            notes="Policy capture",
            buy_box=None,
        )
        db.session.add(decision)
        db.session.commit()
        captured = decision.underwriting_snapshot["rental_comparables"]
        assert captured["matching_version"] == "rent-comp-matching-v1"
        assert captured["criteria"] == {
            "min_matching_comps": 4,
            "max_age_days": 30,
            "max_square_feet_variance_pct": 20.0,
            "max_bathroom_variance": 0.5,
            "require_same_property_type": True,
            "require_same_bedrooms": True,
        }

        policy.max_age_days = 90
        policy.min_matching_comps = 3
        db.session.commit()
        assert decision.underwriting_snapshot["rental_comparables"]["criteria"]["max_age_days"] == 30
        assert decision.underwriting_snapshot["rental_comparables"]["criteria"]["min_matching_comps"] == 4
        db.drop_all()


def test_agent_comp_policy_rejects_a_less_than_three_comp_threshold():
    from app import create_app
    from app.extensions import db
    from app.models import RentCompPolicy, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="policy-validation@example.com")
        db.session.add(agent)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        rejected = client.post(
            "/workspace/settings",
            data={
                "min_matching_comps": "2",
                "max_age_days": "30",
                "max_square_feet_variance_pct": "20",
                "max_bathroom_variance": "0.5",
            },
        )
        assert rejected.status_code == 200
        assert b"Number must be between 3 and 12." in rejected.data
        assert db.session.scalar(db.select(RentCompPolicy).where(RentCompPolicy.user_id == agent.id)) is None
        db.drop_all()
