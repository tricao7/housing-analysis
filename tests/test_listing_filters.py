"""Owner-scoped listing search and operational pipeline filtering tests."""

from decimal import Decimal


def test_listing_pipeline_filters_by_private_search_client_and_latest_decision():
    from app import create_app
    from app.extensions import db
    from app.models import ClientMatter, Listing, ListingDecision, ListingDecisionStatus, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="listing-filter-agent@example.com")
        other = User(email="listing-filter-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        matter = ClientMatter(user_id=agent.id, display_name="Pacific client")
        other_matter = ClientMatter(user_id=other.id, display_name="Other private client")
        db.session.add_all([matter, other_matter])
        db.session.flush()
        matching = Listing(
            user_id=agent.id,
            client_matter_id=matter.id,
            address_line1="101 Pacific Ave",
            city="San Diego",
            state="CA",
            postal_code="92101",
            property_type="Duplex",
            list_price=Decimal("700000"),
        )
        researching = Listing(
            user_id=agent.id,
            address_line1="102 Inland Ave",
            city="San Diego",
            state="CA",
            list_price=Decimal("600000"),
        )
        private_other = Listing(
            user_id=other.id,
            client_matter_id=other_matter.id,
            address_line1="103 Pacific Private Ave",
            city="San Diego",
            state="CA",
            list_price=Decimal("900000"),
        )
        db.session.add_all([matching, researching, private_other])
        db.session.flush()
        db.session.add(
            ListingDecision(
                user_id=agent.id,
                listing_id=matching.id,
                status=ListingDecisionStatus.OFFERED,
                buy_box_snapshot={},
                underwriting_snapshot={},
            )
        )
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        searched = client.get("/listings/?q=Pacific")
        assert searched.status_code == 200
        assert b"101 Pacific Ave" in searched.data
        assert b"103 Pacific Private Ave" not in searched.data
        assert b"102 Inland Ave" not in searched.data

        by_client = client.get(f"/listings/?client_id={matter.id}")
        assert b"101 Pacific Ave" in by_client.data
        assert b"102 Inland Ave" not in by_client.data

        offered = client.get("/listings/?decision_status=offered")
        assert b"101 Pacific Ave" in offered.data
        assert b"102 Inland Ave" not in offered.data
        researching_result = client.get("/listings/?decision_status=no_decision")
        assert b"102 Inland Ave" in researching_result.data
        assert b"101 Pacific Ave" not in researching_result.data

        assert client.get(f"/listings/?client_id={other_matter.id}").status_code == 404
        db.drop_all()
