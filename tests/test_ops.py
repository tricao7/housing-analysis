"""Operational endpoint and browser-security regression tests."""

import json


def test_healthz_and_security_headers_are_available_without_authentication():
    from app import create_app

    app = create_app("testing")
    client = app.test_client()
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "version": "0.1.0"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net" in response.headers[
        "Content-Security-Policy"
    ]
    assert len(response.headers["X-Request-ID"]) == 32
    assert response.headers["X-Request-ID"].isalnum()


def test_readyz_confirms_a_reachable_database():
    from app import create_app
    from app.extensions import db

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        response = app.test_client().get("/readyz")
        assert response.status_code == 200
        assert response.get_json() == {"status": "ready", "version": "0.1.0"}
        db.drop_all()


def test_wsgi_entrypoint_exposes_the_flask_application():
    import wsgi

    assert wsgi.app.name == "app"


def test_doctor_reports_read_only_setup_state_without_exposing_configured_secrets():
    from app import create_app
    from app.extensions import db

    app = create_app("testing")
    app.config["FRED_API_KEY"] = "not-for-output"
    with app.app_context():
        db.create_all()
        result = app.test_cli_runner().invoke(args=["doctor", "--json"])
        assert result.exit_code == 0, result.output
        diagnostics = json.loads(result.output)
        assert any(item["name"] == "Application version" and item["detail"] == "0.1.0" for item in diagnostics)
        assert any(item["name"] == "Database" and item["status"] == "pass" for item in diagnostics)
        assert any(item["name"] == "Migrations" and item["status"] == "warn" for item in diagnostics)
        assert "not-for-output" not in result.output

        strict = app.test_cli_runner().invoke(args=["doctor", "--strict"])
        assert strict.exit_code == 1
        assert "Doctor summary:" in strict.output
        db.drop_all()
