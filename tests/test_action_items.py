"""Private agent action-item workflow and review-queue regression tests."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest


def test_action_items_are_private_linkable_reviewable_and_exported():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ClientMatter, Listing, User
    from app.services.review_queue import build_review_queue
    from app.services.workspace_export import export_workspace

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="task-agent@example.com")
        other = User(email="task-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        matter = ClientMatter(user_id=agent.id, display_name="Task client")
        db.session.add(matter)
        db.session.flush()
        listing = Listing(
            user_id=agent.id,
            client_matter_id=matter.id,
            address_line1="4 Task Ave",
            city="San Diego",
            state="CA",
            list_price=700000,
        )
        db.session.add(listing)
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        created = client.post(
            "/workspace/tasks/new",
            data={
                "title": "Verify current rent concessions",
                "due_on": (date.today() - timedelta(days=1)).isoformat(),
                "priority": "high",
                "status": "open",
                "client_matter_id": str(matter.id),
                "listing_id": str(listing.id),
                "notes": "Confirm with current source.",
            },
        )
        assert created.status_code == 302
        item = db.session.scalar(db.select(ActionItem).where(ActionItem.user_id == agent.id))
        assert item.client_matter_id == matter.id
        assert item.listing_id == listing.id
        board = client.get("/workspace/tasks")
        assert board.status_code == 200
        assert b"Verify current rent concessions" in board.data
        assert b"Overdue" in board.data

        queue = build_review_queue(agent, today=date.today())
        assert len(queue.tasks) == 1
        assert queue.tasks[0]["reason"].startswith("Overdue")
        exported = export_workspace(agent)
        assert exported["action_items"][0]["title"] == "Verify current rent concessions"
        calendar = client.get("/workspace/tasks/calendar.ics")
        assert calendar.status_code == 200
        assert calendar.mimetype == "text/calendar"
        assert b"Verify current rent concessions" in calendar.data
        assert calendar.headers["Cache-Control"] == "no-store, private"

        completed = client.post(f"/workspace/tasks/{item.id}/complete")
        assert completed.status_code == 302
        assert db.session.get(ActionItem, item.id).status.value == "completed"
        assert not build_review_queue(agent, today=date.today()).tasks

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(other)
            from app.blueprints.workspace.routes import task_detail

            with pytest.raises(NotFound):
                task_detail(item.id)
        db.drop_all()


def test_icalendar_export_escapes_text_uses_crlf_and_folds_long_lines():
    from app.models import ActionItemStatus
    from app.services.calendar_export import action_items_to_icalendar

    item = SimpleNamespace(
        id=42,
        title="Review, rent; concessions " + "x" * 100,
        due_on=date(2026, 8, 2),
        notes="Line one\nLine two",
        priority=SimpleNamespace(value="high"),
        status=ActionItemStatus.OPEN,
        client_matter=None,
        listing=None,
    )
    calendar = action_items_to_icalendar([item])
    assert calendar.startswith("BEGIN:VCALENDAR\r\n")
    assert calendar.endswith("END:VCALENDAR\r\n")
    assert "DTSTART;VALUE=DATE:20260802" in calendar
    assert "DTEND;VALUE=DATE:20260803" in calendar
    assert "SUMMARY:Review\\, rent\\; concessions" in calendar
    assert "DESCRIPTION:Line one\\nLine two" in calendar
    assert "\r\n " in calendar


def test_deleting_client_or_listing_preserves_action_item_but_clears_only_context():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ClientMatter, Listing, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="task-context@example.com")
        db.session.add(user)
        db.session.flush()
        matter = ClientMatter(user_id=user.id, display_name="Context matter")
        db.session.add(matter)
        db.session.flush()
        listing = Listing(
            user_id=user.id,
            client_matter_id=matter.id,
            address_line1="5 Context Ave",
            city="San Diego",
            state="CA",
            list_price=650000,
        )
        db.session.add(listing)
        db.session.flush()
        action = ActionItem(
            user_id=user.id,
            client_matter_id=matter.id,
            listing_id=listing.id,
            title="Retain task history",
            due_on=date.today(),
        )
        db.session.add(action)
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        assert client.post(f"/workspace/clients/{matter.id}/delete").status_code == 302
        retained = db.session.get(ActionItem, action.id)
        assert retained is not None
        assert retained.client_matter_id is None
        assert retained.listing_id == listing.id

        db.session.delete(listing)
        db.session.commit()
        assert db.session.get(ActionItem, action.id).listing_id is None
        db.drop_all()


def test_action_item_filters_scope_context_to_the_signed_in_agent_and_keep_history_out_of_due_views():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ActionItemPriority, ActionItemStatus, ClientMatter, Listing, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="filter-agent@example.com")
        other = User(email="filter-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        matter = ClientMatter(user_id=agent.id, display_name="Filter client")
        other_matter = ClientMatter(user_id=other.id, display_name="Other client")
        db.session.add_all([matter, other_matter])
        db.session.flush()
        listing = Listing(
            user_id=agent.id,
            client_matter_id=matter.id,
            address_line1="17 Filter Avenue",
            city="San Diego",
            state="CA",
            list_price=610000,
        )
        db.session.add(listing)
        db.session.flush()
        db.session.add_all(
            [
                ActionItem(
                    user_id=agent.id,
                    client_matter_id=matter.id,
                    listing_id=listing.id,
                    title="Overdue high-priority rent check",
                    due_on=date.today() - timedelta(days=1),
                    priority=ActionItemPriority.HIGH,
                ),
                ActionItem(
                    user_id=agent.id,
                    title="Future general follow-up",
                    due_on=date.today() + timedelta(days=10),
                    priority=ActionItemPriority.LOW,
                ),
                ActionItem(
                    user_id=agent.id,
                    title="Completed historical follow-up",
                    due_on=date.today() - timedelta(days=10),
                    status=ActionItemStatus.COMPLETED,
                    priority=ActionItemPriority.NORMAL,
                ),
            ]
        )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        overdue = client.get(
            f"/workspace/tasks?status=open&due=overdue&client_matter_id={matter.id}&listing_id={listing.id}"
        )
        assert overdue.status_code == 200
        assert b"Overdue high-priority rent check" in overdue.data
        assert b"Future general follow-up" not in overdue.data
        assert b"Completed historical follow-up" not in overdue.data
        assert b"<strong>1</strong> overdue" in overdue.data

        # A foreign context ID is deliberately ignored, avoiding an ID-existence oracle and
        # never filtering this user's queue through another workspace's records.
        foreign_context = client.get(f"/workspace/tasks?client_matter_id={other_matter.id}")
        assert foreign_context.status_code == 200
        assert b"Overdue high-priority rent check" in foreign_context.data

        completed = client.get("/workspace/tasks?status=completed&due=overdue")
        assert completed.status_code == 200
        assert b"Completed historical follow-up" not in completed.data
        assert b"No historical action items match this view." in completed.data
        db.drop_all()
