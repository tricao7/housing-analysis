"""Regression tests for private, repeatable property diligence follow-ups."""

from datetime import date, timedelta
from decimal import Decimal

import pytest


def _listing(user_id, **overrides):
    from app.models import Listing

    values = {
        "user_id": user_id,
        "address_line1": "900 Diligence Way",
        "city": "San Diego",
        "state": "CA",
        "list_price": Decimal("750000"),
    }
    values.update(overrides)
    return Listing(**values)


def test_property_diligence_is_private_idempotent_and_tracks_existing_history():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ActionItemStatus, User
    from app.services.property_diligence import PROPERTY_DILIGENCE_STEPS, build_property_diligence

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="diligence-agent@example.com")
        other = User(email="diligence-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = _listing(agent.id)
        db.session.add(listing)
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        detail = client.get(f"/listings/{listing.id}")
        assert detail.status_code == 200
        assert b"PROPERTY DILIGENCE" in detail.data
        assert b"Create research checklist" in detail.data

        created = client.post(f"/listings/{listing.id}/diligence")
        assert created.status_code == 302
        tasks = db.session.execute(
            db.select(ActionItem).where(ActionItem.listing_id == listing.id).order_by(ActionItem.due_on)
        ).scalars().all()
        assert [task.title for task in tasks] == [step.title for step in PROPERTY_DILIGENCE_STEPS]
        assert all(task.user_id == agent.id and task.status == ActionItemStatus.OPEN for task in tasks)
        assert [task.due_on for task in tasks] == [date.today() + timedelta(days=step.due_offset_days) for step in PROPERTY_DILIGENCE_STEPS]

        repeat = client.post(f"/listings/{listing.id}/diligence")
        assert repeat.status_code == 302
        assert len(
            db.session.execute(db.select(ActionItem).where(ActionItem.listing_id == listing.id)).scalars().all()
        ) == len(PROPERTY_DILIGENCE_STEPS)

        tasks[0].status = ActionItemStatus.COMPLETED
        tasks[1].status = ActionItemStatus.CANCELED
        db.session.commit()
        progress = build_property_diligence(tasks)
        assert progress.complete_count == 1
        assert [item.state for item in progress.items[:2]] == ["completed", "canceled"]
        assert not progress.is_complete

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context(f"/listings/{listing.id}/diligence", method="POST"):
            login_user(other)
            from app.blueprints.listings.routes import create_property_diligence

            with pytest.raises(NotFound):
                create_property_diligence(listing.id)
        db.drop_all()
