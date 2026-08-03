"""Tests for private lender scope and explicit self-service account deletion."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError


def test_lender_name_is_unique_only_within_a_private_workspace():
    from app import create_app
    from app.extensions import db
    from app.models import Lender, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        first = User(email="lender-first@example.com")
        second = User(email="lender-second@example.com")
        db.session.add_all([first, second])
        db.session.flush()
        db.session.add_all([Lender(user_id=first.id, name="Community Bank"), Lender(user_id=second.id, name="Community Bank")])
        db.session.commit()
        db.session.add(Lender(user_id=first.id, name="Community Bank"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        db.drop_all()


def test_confirmed_account_deletion_removes_private_records_but_keeps_shared_market_snapshot():
    from app import create_app
    from app.extensions import db
    from app.models import AreaBrief, AreaRecommendation, AreaSnapshot, BuyBox, Lender, Listing, Region, RegionLevel, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="delete-me@example.com", display_name="Delete me")
        user.set_password("a-safe-password")
        region = Region(zillow_region_id=9909, region_level=RegionLevel.METRO, name="Shared Metro")
        db.session.add_all([user, region])
        db.session.flush()
        snapshot = AreaSnapshot(
            region_id=region.id,
            as_of_date=date(2025, 1, 1),
            scoring_version="test",
            opportunity_score=50,
            confidence_score=50,
            growth_score=50,
            rental_demand_score=50,
            affordability_score=50,
            risk_score=50,
            recommendation=AreaRecommendation.MONITOR,
            freshness_days=1,
            missing_inputs=[],
            evidence=[],
            inputs={},
        )
        listing = Listing(user_id=user.id, address_line1="1 Delete St", city="San Diego", state="CA", list_price=Decimal("500000"))
        db.session.add_all([snapshot, listing, BuyBox(user_id=user.id, name="Delete box", property_types=[], down_payment_pct=25, interest_rate_pct=6, loan_term_years=30, vacancy_rate_pct=5), Lender(user_id=user.id, name="Delete lender")])
        db.session.flush()
        db.session.add(
            AreaBrief(
                user_id=user.id,
                snapshot_id=snapshot.id,
                provider="test",
                model="test",
                prompt_inputs={},
                content="Private brief",
            )
        )
        db.session.commit()
        client = app.test_client()
        client.post("/auth/login", data={"email": user.email, "password": "a-safe-password"})
        not_confirmed = client.post("/workspace/account/delete", data={"confirmation": "keep", "current_password": "a-safe-password"}, follow_redirects=False)
        assert not_confirmed.status_code == 302
        assert db.session.get(User, user.id) is not None
        deleted = client.post("/workspace/account/delete", data={"confirmation": "DELETE", "current_password": "a-safe-password"}, follow_redirects=False)
        assert deleted.status_code == 302
        assert db.session.get(User, user.id) is None
        assert not db.session.scalar(db.select(Listing).where(Listing.address_line1 == "1 Delete St"))
        assert not db.session.scalar(db.select(BuyBox).where(BuyBox.name == "Delete box"))
        assert not db.session.scalar(db.select(Lender).where(Lender.name == "Delete lender"))
        assert not db.session.scalar(db.select(AreaBrief).where(AreaBrief.content == "Private brief"))
        assert db.session.get(AreaSnapshot, snapshot.id) is not None
        assert client.get("/workspace/settings").status_code == 302
        db.drop_all()
