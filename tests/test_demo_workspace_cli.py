"""Synthetic demo-workspace CLI onboarding regression tests."""


def test_demo_workspace_cli_creates_only_synthetic_private_workflow_records_and_never_overwrites():
    from app import create_app
    from app.extensions import db
    from app.models import ActionItem, BuyBox, ClientMatter, Listing, ListingDecision, RentalComparable, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        runner = app.test_cli_runner()
        result = runner.invoke(
            args=[
                "create-demo-workspace",
                "--email",
                "demo-cli@example.com",
                "--password",
                "a-strong-demo-password",
            ]
        )
        assert result.exit_code == 0, result.output
        assert "synthetic private demo workspace" in result.output
        user = db.session.scalar(db.select(User).where(User.email == "demo-cli@example.com"))
        assert user is not None
        assert user.check_password("a-strong-demo-password")
        assert db.session.scalar(db.select(db.func.count()).select_from(ClientMatter)) == 1
        assert db.session.scalar(db.select(db.func.count()).select_from(Listing)) == 1
        assert db.session.scalar(db.select(db.func.count()).select_from(RentalComparable)) == 3
        assert db.session.scalar(db.select(db.func.count()).select_from(BuyBox)) == 1
        assert db.session.scalar(db.select(db.func.count()).select_from(ListingDecision)) == 1
        assert db.session.scalar(db.select(db.func.count()).select_from(ActionItem)) == 1

        repeat = runner.invoke(
            args=[
                "create-demo-workspace",
                "--email",
                "demo-cli@example.com",
                "--password",
                "a-strong-demo-password",
            ]
        )
        assert repeat.exit_code != 0
        assert "never overwrites data" in repeat.output
        assert db.session.scalar(db.select(db.func.count()).select_from(Listing)) == 1
        db.drop_all()


def test_demo_workspace_cli_rejects_emails_the_sign_in_form_cannot_accept():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        result = app.test_cli_runner().invoke(
            args=[
                "create-demo-workspace",
                "--email",
                "not-an-email",
                "--password",
                "a-strong-demo-password",
            ]
        )

        assert result.exit_code != 0
        assert "valid sign-in email" in result.output
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 0
        db.drop_all()
