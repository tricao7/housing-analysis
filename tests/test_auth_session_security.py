"""Authentication-boundary tests for private workspace session state."""


def test_login_and_logout_discard_unrelated_session_state():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="session-login@example.com", display_name="Session login")
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["anonymous_marker"] = "discard-before-login"

        logged_in = client.post(
            "/auth/login",
            data={"email": user.email, "password": "a-safe-password"},
            follow_redirects=False,
        )
        assert logged_in.status_code == 302
        with client.session_transaction() as session:
            assert session.get("_user_id") == str(user.id)
            assert "anonymous_marker" not in session
            session["private_marker"] = "discard-on-logout"

        logged_out = client.post("/auth/logout", follow_redirects=False)
        assert logged_out.status_code == 302
        with client.session_transaction() as session:
            assert "_user_id" not in session
            assert "private_marker" not in session
        db.drop_all()


def test_registration_starts_a_clean_authenticated_session():
    from app import create_app
    from app.extensions import db

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        client = app.test_client()
        with client.session_transaction() as session:
            session["anonymous_marker"] = "discard-before-registration"

        registered = client.post(
            "/auth/register",
            data={
                "display_name": "New agent",
                "email": "session-register@example.com",
                "password": "a-safe-password",
            },
            follow_redirects=False,
        )
        assert registered.status_code == 302
        with client.session_transaction() as session:
            assert "_user_id" in session
            assert "anonymous_marker" not in session
        db.drop_all()
