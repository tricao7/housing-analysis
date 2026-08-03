"""Shared accessibility semantics for keyboard and assistive-technology users."""


def test_shared_shell_and_invalid_form_expose_accessible_navigation_and_errors():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="a11y@example.com")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True

        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert b'href="#main-content"' in dashboard.data
        assert b'id="main-content"' in dashboard.data
        assert b'aria-label="Primary navigation"' in dashboard.data
        assert b'data-nav-toggle' in dashboard.data
        assert b'aria-controls="primary-navigation"' in dashboard.data
        assert b'id="primary-navigation"' in dashboard.data
        assert b"aria-current=page" in dashboard.data
        assert b"chart.js@4.4.4" in dashboard.data
        assert b"sha384-NrKB+u6Ts6AtkIhwPixiKTzgSKNblyhlk0Sohlgar9UHUBzai/sgnNNWWd291xqt" in dashboard.data

        invalid_listing = client.post("/listings/new", data={})
        assert invalid_listing.status_code == 200
        assert b'aria-describedby="address_line1-errors"' in invalid_listing.data
        assert b'id="address_line1-errors"' in invalid_listing.data
        assert b'role="alert"' in invalid_listing.data
        db.drop_all()
