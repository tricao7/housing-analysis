"""Tests for private, credential-free workspace portability exports."""

from decimal import Decimal


def test_workspace_export_is_limited_to_the_current_user_and_excludes_credentials():
    from app import create_app
    from app.extensions import db
    from app.models import BuyBox, Listing, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        owner = User(email="export-owner@example.com", display_name="Export Owner")
        owner.set_password("very-private-password")
        other = User(email="export-other@example.com", display_name="Export Other")
        other.set_password("another-private-password")
        db.session.add_all([owner, other])
        db.session.flush()
        db.session.add_all(
            [
                BuyBox(
                    user_id=owner.id,
                    name="Owner criteria",
                    property_types=["Duplex"],
                    down_payment_pct=25,
                    interest_rate_pct=6,
                    loan_term_years=30,
                    vacancy_rate_pct=5,
                ),
                Listing(
                    user_id=owner.id,
                    address_line1="1 Export Lane",
                    city="San Diego",
                    state="CA",
                    list_price=Decimal("500000"),
                ),
                Listing(
                    user_id=other.id,
                    address_line1="2 Private Lane",
                    city="Los Angeles",
                    state="CA",
                    list_price=Decimal("700000"),
                ),
            ]
        )
        db.session.commit()
        client = app.test_client()
        login = client.post(
            "/auth/login",
            data={"email": owner.email, "password": "very-private-password"},
            follow_redirects=False,
        )
        assert login.status_code == 302
        response = client.get("/workspace/export.json")
        payload = response.get_json()
        body = response.get_data(as_text=True)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store, private"
        assert response.headers["Content-Disposition"] == "attachment; filename=housing-intelligence-workspace.json"
        assert payload["schema_version"] == "workspace-export-v2"
        assert payload["user"]["email"] == owner.email
        assert payload["buy_boxes"][0]["name"] == "Owner criteria"
        assert payload["listings"][0]["address"].startswith("1 Export Lane")
        assert "2 Private Lane" not in body
        assert owner.password_hash not in body
        assert "very-private-password" not in body
        db.drop_all()


def test_workspace_settings_and_export_require_authentication():
    from app import create_app

    app = create_app("testing")
    client = app.test_client()
    assert client.get("/workspace/settings").status_code == 302
    assert client.get("/workspace/export.json").status_code == 302
