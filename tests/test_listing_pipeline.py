"""Private property-pipeline board regression coverage."""

from datetime import date
from decimal import Decimal


def _listing(user_id, address):
    from app.models import Listing

    return Listing(
        user_id=user_id,
        address_line1=address,
        city="San Diego",
        state="CA",
        list_price=Decimal("600000"),
        property_type="Duplex",
    )


def test_private_pipeline_keeps_no_decision_distinct_and_surfaces_the_next_action():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ActionItemPriority, ClientMatter, ListingDecision, ListingDecisionStatus, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="pipeline-agent@example.com")
        other = User(email="pipeline-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        matter = ClientMatter(user_id=agent.id, display_name="Pipeline client")
        db.session.add(matter)
        db.session.flush()
        no_decision = _listing(agent.id, "10 No Decision Avenue")
        researching = _listing(agent.id, "20 Researching Avenue")
        pursuing = _listing(agent.id, "30 Pursuing Avenue")
        passed = _listing(agent.id, "40 Passed Avenue")
        private_other = _listing(other.id, "50 Private Avenue")
        pursuing.client_matter_id = matter.id
        db.session.add_all([no_decision, researching, pursuing, passed, private_other])
        db.session.flush()
        db.session.add_all(
            [
                ListingDecision(
                    user_id=agent.id,
                    listing_id=researching.id,
                    status=ListingDecisionStatus.RESEARCHING,
                    buy_box_snapshot={},
                    underwriting_snapshot={},
                ),
                ListingDecision(
                    user_id=agent.id,
                    listing_id=pursuing.id,
                    status=ListingDecisionStatus.PURSUING,
                    buy_box_snapshot={},
                    underwriting_snapshot={},
                ),
                ListingDecision(
                    user_id=agent.id,
                    listing_id=passed.id,
                    status=ListingDecisionStatus.PASSED,
                    buy_box_snapshot={},
                    underwriting_snapshot={},
                ),
            ]
        )
        db.session.add(
            ActionItem(
                user_id=agent.id,
                listing_id=pursuing.id,
                title="Verify insurance quote",
                due_on=date.today(),
                priority=ActionItemPriority.HIGH,
            )
        )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        board = client.get("/listings/pipeline")
        assert board.status_code == 200
        assert b"PRIVATE AGENT PIPELINE" in board.data
        assert b"10 No Decision Avenue" in board.data
        assert b"20 Researching Avenue" in board.data
        assert b"30 Pursuing Avenue" in board.data
        assert b"40 Passed Avenue" in board.data
        assert b"50 Private Avenue" not in board.data
        assert b"No decision record" in board.data
        assert b"Verify insurance quote" in board.data
        assert b"Due today" in board.data
        db.drop_all()


def test_pipeline_service_places_no_decision_and_explicit_researching_in_the_same_work_stage_but_labels_them_honestly():
    from app.models import ListingDecision, ListingDecisionStatus
    from app.services.listing_pipeline import build_listing_pipeline

    no_decision = _listing(1, "No Decision")
    researching = _listing(1, "Researching")
    researching.decisions = [
        ListingDecision(
            user_id=1,
            listing_id=1,
            status=ListingDecisionStatus.RESEARCHING,
            buy_box_snapshot={},
            underwriting_snapshot={},
        )
    ]
    columns = build_listing_pipeline([no_decision, researching])
    research_column = next(column for column in columns if column.key == "researching")

    assert [card.listing.address_line1 for card in research_column.cards] == ["No Decision", "Researching"]
    assert [card.decision_label for card in research_column.cards] == ["No decision record", "Researching"]
