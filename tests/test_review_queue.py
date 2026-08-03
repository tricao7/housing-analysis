"""Tests for private review-queue prioritization and review mutations."""

from datetime import date, datetime, timedelta

import pytest


def test_review_queue_surfaces_stale_research_unresolved_listings_and_unavailable_sources():
    from app import create_app
    from app.extensions import db
    from app.models import (
        CoverageStatus,
        DataSourceCoverage,
        Listing,
        Region,
        RegionLevel,
        SavedArea,
        SavedAreaStatus,
        User,
    )
    from app.services.review_queue import build_review_queue

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="review@example.com", display_name="Reviewer")
        region = Region(zillow_region_id=9900, region_level=RegionLevel.METRO, name="Review Metro")
        db.session.add_all([user, region])
        db.session.flush()
        db.session.add_all(
            [
                SavedArea(
                    user_id=user.id,
                    region_id=region.id,
                    status=SavedAreaStatus.RESEARCHING,
                        last_reviewed_at=datetime.utcnow() - timedelta(days=32),
                ),
                Listing(
                    user_id=user.id,
                    address_line1="1 Review St",
                    city="Review City",
                    state="CA",
                    list_price=300000,
                ),
                DataSourceCoverage(
                    source="fhfa",
                    series_code="coverage",
                    geography="national",
                    cadence="monthly/quarterly",
                    license_label="Public",
                    status=CoverageStatus.UNAVAILABLE,
                    region_count=0,
                    warning="No official extract loaded.",
                ),
            ]
        )
        db.session.commit()
        queue = build_review_queue(user, today=date.today(), area_days=30, listing_days=14)
        assert len(queue.areas) == 1
        assert queue.areas[0]["reason"].startswith("Last reviewed")
        assert len(queue.listings) == 1
        assert queue.listings[0]["reason"] == "No decision record yet"
        assert len(queue.rental_comparables) == 1
        assert "Add subject property type" in queue.rental_comparables[0]["reason"]
        assert len(queue.sources) == 1
        assert queue.sources[0]["source"] == "fhfa"
        db.drop_all()


def test_review_queue_prioritizes_weak_rental_comp_evidence_and_ignores_sufficient_or_terminal_listings():
    from app import create_app
    from app.extensions import db
    from app.models import Listing, ListingDecision, ListingDecisionStatus, RentalComparable, User
    from app.services.review_queue import build_review_queue

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="rent-review@example.com", display_name="Rent reviewer")
        db.session.add(user)
        db.session.flush()
        weak = Listing(
            user_id=user.id,
            address_line1="1 Weak Rent St",
            city="San Diego",
            state="CA",
            list_price=500000,
            property_type="Duplex",
            bedrooms=3,
            bathrooms=2,
            square_feet=1500,
        )
        sufficient = Listing(
            user_id=user.id,
            address_line1="2 Strong Rent St",
            city="San Diego",
            state="CA",
            list_price=500000,
            property_type="Duplex",
            bedrooms=3,
            bathrooms=2,
            square_feet=1500,
        )
        terminal = Listing(
            user_id=user.id,
            address_line1="3 Passed Rent St",
            city="San Diego",
            state="CA",
            list_price=500000,
            property_type="Duplex",
            bedrooms=3,
            bathrooms=2,
            square_feet=1500,
        )
        db.session.add_all([weak, sufficient, terminal])
        db.session.flush()
        for listing, traceable in ((weak, False), (sufficient, True), (terminal, False)):
            for index in range(1, 4):
                db.session.add(
                    RentalComparable(
                        user_id=user.id,
                        listing_id=listing.id,
                        address_label=f"{listing.id}-{index} Comp",
                        city="San Diego",
                        state="CA",
                        property_type="Duplex",
                        bedrooms=3,
                        bathrooms=2,
                        square_feet=1500,
                        monthly_rent=4200,
                        observed_on=date.today() - timedelta(days=index),
                        source_label=("MLS" if not traceable or index % 2 else "Broker tour"),
                        source_url=f"https://example.com/comp/{listing.id}/{index}" if traceable else None,
                    )
                )
        db.session.add(
            ListingDecision(
                listing_id=terminal.id,
                user_id=user.id,
                status=ListingDecisionStatus.PASSED,
                buy_box_snapshot={},
                underwriting_snapshot={},
            )
        )
        db.session.commit()

        queue = build_review_queue(user, today=date.today())
        assert [item["listing"].id for item in queue.rental_comparables] == [weak.id]
        assert "Rental evidence is limited (69/100)." in queue.rental_comparables[0]["reason"]
        assert "Add traceable source links." in queue.rental_comparables[0]["reason"]
        db.drop_all()


def test_review_queue_excludes_terminal_listing_decisions_and_protects_area_review_mutation():
    from flask_login import login_user
    from werkzeug.exceptions import NotFound

    from app import create_app
    from app.blueprints.workspace.routes import mark_area_reviewed
    from app.extensions import db
    from app.models import Listing, ListingDecision, ListingDecisionStatus, Region, RegionLevel, SavedArea, SavedAreaStatus, User
    from app.services.review_queue import build_review_queue

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="owner-review@example.com", display_name="Owner")
        other = User(email="other-review@example.com", display_name="Other")
        region = Region(zillow_region_id=9901, region_level=RegionLevel.METRO, name="Owner Metro")
        db.session.add_all([user, other, region])
        db.session.flush()
        listing = Listing(user_id=user.id, address_line1="2 Review St", city="Review City", state="CA", list_price=300000)
        saved = SavedArea(user_id=user.id, region_id=region.id, status=SavedAreaStatus.RESEARCHING)
        db.session.add_all([listing, saved])
        db.session.flush()
        db.session.add(
            ListingDecision(
                listing_id=listing.id,
                user_id=user.id,
                status=ListingDecisionStatus.PASSED,
                buy_box_snapshot={},
                underwriting_snapshot={},
            )
        )
        db.session.commit()
        assert not build_review_queue(user).listings
        with app.test_request_context():
            login_user(other)
            with pytest.raises(NotFound):
                mark_area_reviewed(region.id)
        with app.test_request_context():
            login_user(user)
            response = mark_area_reviewed(region.id)
            assert response.status_code == 302
        assert saved.last_reviewed_at is not None
        db.drop_all()


def test_review_page_renders_authenticated_queue():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="review-page@example.com", display_name="Review page")
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        client.post("/auth/login", data={"email": user.email, "password": "a-safe-password"})
        response = client.get("/workspace/review")
        assert response.status_code == 200
        assert b"Review queue" in response.data
        assert b"Rental comps needing review" in response.data
        assert b"Source coverage warnings" in response.data
        db.drop_all()
