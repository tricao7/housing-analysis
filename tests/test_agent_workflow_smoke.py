"""Synthetic authenticated smoke coverage for the core solo-agent workflow."""


def test_synthetic_agent_can_complete_and_revisit_the_private_workflow():
    """Protect the release-critical path without using production or personal data."""
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, ClientMatter, Listing, ListingDecision, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        runner = app.test_cli_runner()
        created = runner.invoke(
            args=[
                "create-demo-workspace",
                "--email",
                "workflow-smoke@example.com",
                "--password",
                "a-strong-demo-password",
            ]
        )
        assert created.exit_code == 0, created.output

        agent = db.session.scalar(db.select(User).where(User.email == "workflow-smoke@example.com"))
        matter = db.session.scalar(db.select(ClientMatter).where(ClientMatter.user_id == agent.id))
        listing = db.session.scalar(db.select(Listing).where(Listing.user_id == agent.id))
        decision = db.session.scalar(
            db.select(ListingDecision).where(ListingDecision.listing_id == listing.id)
        )
        action_item = db.session.scalar(db.select(ActionItem).where(ActionItem.user_id == agent.id))

        client = app.test_client()
        signed_in = client.post(
            "/auth/login",
            data={"email": agent.email, "password": "a-strong-demo-password"},
            follow_redirects=True,
        )
        assert signed_in.status_code == 200
        assert b"AGENT COMMAND CENTER" in signed_in.data

        pages = {
            f"/workspace/clients/{matter.id}": b"Linked listings",
            "/listings/pipeline": b"Property research flow",
            f"/listings/{listing.id}": b"Private, source-backed rent evidence",
            f"/listings/{listing.id}/decisions/{decision.id}": b"Rental-comparable evidence captured",
            f"/listings/{listing.id}/decisions/{decision.id}/report": b"IMMUTABLE PROPERTY DECISION REPORT",
            f"/workspace/tasks/{action_item.id}": b"Verify current rent concessions",
            "/workspace/review": b"Rental comps needing review",
            "/intelligence/coverage": b"Data coverage",
            "/workspace/settings": b"Download your workspace",
        }
        for path, expected_text in pages.items():
            response = client.get(path)
            assert response.status_code == 200, path
            assert expected_text in response.data, path

        exported = client.get("/workspace/export.json")
        assert exported.status_code == 200
        assert exported.headers["Cache-Control"] == "no-store, private"
        payload = exported.get_json()
        assert payload["user"]["email"] == agent.email
        assert len(payload["listings"]) == 1
        assert payload["listings"][0]["rental_comparables"]
        assert payload["listings"][0]["decision_records"]
        db.drop_all()
