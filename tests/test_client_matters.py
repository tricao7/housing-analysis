"""Private, privacy-minimized client-matter workflow regression tests."""

import pytest


def test_client_matter_lifecycle_links_listings_exports_data_and_preserves_listing_on_removal():
    from app import create_app
    from app.extensions import db
    from app.models import ClientMatter, Listing, User
    from app.services.workspace_export import export_workspace

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="client-agent@example.com")
        other = User(email="client-other@example.com")
        db.session.add_all([agent, other])
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        created = client.post(
            "/workspace/clients/new",
            data={"display_name": "Garcia purchase search", "stage": "active", "notes": "Needs rental comps."},
        )
        assert created.status_code == 302
        matter = db.session.scalar(db.select(ClientMatter).where(ClientMatter.user_id == agent.id))
        assert matter.display_name == "Garcia purchase search"
        assert matter.stage.value == "active"

        listing_created = client.post(
            "/listings/new",
            data={
                "address_line1": "1 Client Way",
                "city": "San Diego",
                "state": "CA",
                "list_price": "650000",
                "client_matter_id": str(matter.id),
                "region_id": "0",
            },
        )
        assert listing_created.status_code == 302
        listing = db.session.scalar(db.select(Listing).where(Listing.user_id == agent.id))
        assert listing.client_matter_id == matter.id
        detail = client.get(f"/workspace/clients/{matter.id}")
        assert detail.status_code == 200
        assert b"1 Client Way" in detail.data

        exported = export_workspace(agent)
        assert exported["client_matters"][0]["display_name"] == "Garcia purchase search"
        assert exported["listings"][0]["client_matter"]["id"] == matter.id

        removed = client.post(f"/workspace/clients/{matter.id}/delete")
        assert removed.status_code == 302
        retained_listing = db.session.get(Listing, listing.id)
        assert retained_listing is not None
        assert retained_listing.client_matter_id is None

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        replacement = ClientMatter(user_id=agent.id, display_name="Private matter")
        db.session.add(replacement)
        db.session.commit()
        with app.test_request_context():
            login_user(other)
            from app.blueprints.workspace.routes import client_detail

            with pytest.raises(NotFound):
                client_detail(replacement.id)
        db.drop_all()


def test_client_matter_is_removed_with_its_owner_but_never_exposes_contact_fields():
    from app import create_app
    from app.extensions import db
    from app.models import ClientMatter, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="delete-client-agent@example.com")
        db.session.add(agent)
        db.session.flush()
        matter = ClientMatter(user_id=agent.id, display_name="Privacy-safe matter", notes="Private notes")
        db.session.add(matter)
        db.session.commit()

        assert not {"email", "phone", "contact_name", "owner_name"} & set(ClientMatter.__table__.columns.keys())
        db.session.delete(agent)
        db.session.commit()
        assert db.session.get(ClientMatter, matter.id) is None
        db.drop_all()
