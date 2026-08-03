"""Synthetic demo acceptance coverage for the primary authenticated agent workflow."""


def test_synthetic_demo_workspace_supports_the_primary_agent_journey_end_to_end():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ClientMatter, Listing, ListingDecision

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        runner = app.test_cli_runner()
        result = runner.invoke(
            args=[
                "create-demo-workspace",
                "--email",
                "demo-e2e@example.com",
                "--password",
                "a-strong-demo-password",
            ]
        )
        assert result.exit_code == 0, result.output
        matter = db.session.scalar(db.select(ClientMatter))
        listing = db.session.scalar(db.select(Listing))
        action_item = db.session.scalar(db.select(ActionItem))
        decision = db.session.scalar(db.select(ListingDecision))

        client = app.test_client()
        login = client.post(
            "/auth/login",
            data={"email": "demo-e2e@example.com", "password": "a-strong-demo-password"},
            follow_redirects=True,
        )
        assert login.status_code == 200
        assert b"AGENT COMMAND CENTER" in login.data
        assert b"Example buyer matter" in login.data
        assert b"Verify current rent concessions" in login.data

        matter_page = client.get(f"/workspace/clients/{matter.id}")
        assert matter_page.status_code == 200
        assert b"123 Example Avenue" in matter_page.data

        task_board = client.get("/workspace/tasks")
        assert task_board.status_code == 200
        assert b"Verify current rent concessions" in task_board.data
        calendar = client.get("/workspace/tasks/calendar.ics")
        assert calendar.status_code == 200
        assert b"BEGIN:VCALENDAR" in calendar.data

        listing_page = client.get(f"/listings/{listing.id}")
        assert listing_page.status_code == 200
        assert b"RENTAL COMPARABLES" in listing_page.data
        assert b"Apply $5,100/mo" in listing_page.data
        decision_page = client.get(f"/listings/{listing.id}/decisions/{decision.id}")
        assert decision_page.status_code == 200
        assert b"Print immutable report" in decision_page.data
        immutable_report = client.get(f"/listings/{listing.id}/decisions/{decision.id}/report")
        assert immutable_report.status_code == 200
        assert b"IMMUTABLE PROPERTY DECISION REPORT" in immutable_report.data

        complete = client.post(f"/workspace/tasks/{action_item.id}/complete", follow_redirects=True)
        assert complete.status_code == 200
        assert b"Action item completed." in complete.data
        db.drop_all()
