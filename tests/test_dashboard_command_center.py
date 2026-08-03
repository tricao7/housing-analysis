"""Dashboard command-center visibility and private workspace scoping tests."""

from datetime import date, timedelta


def test_dashboard_shows_only_current_agents_command_center_records():
    from app import create_app
    from app.extensions import db
    from app.models import (
        ActionItem,
        ClientMatter,
        ClientMatterStage,
        CoverageStatus,
        DataSourceCoverage,
        Listing,
        User,
    )

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="command-agent@example.com")
        other = User(email="command-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        matter = ClientMatter(
            user_id=agent.id, display_name="Command client", stage=ClientMatterStage.ACTIVE
        )
        other_matter = ClientMatter(
            user_id=other.id, display_name="Other client", stage=ClientMatterStage.ACTIVE
        )
        db.session.add_all([matter, other_matter])
        db.session.flush()
        listing = Listing(
            user_id=agent.id,
            client_matter_id=matter.id,
            address_line1="8 Command Ave",
            city="San Diego",
            state="CA",
            list_price=800000,
        )
        db.session.add(listing)
        db.session.flush()
        db.session.add_all(
            [
                ActionItem(
                    user_id=agent.id,
                    client_matter_id=matter.id,
                    listing_id=listing.id,
                    title="Agent overdue follow-up",
                    due_on=date.today() - timedelta(days=1),
                ),
                ActionItem(
                    user_id=other.id,
                    client_matter_id=other_matter.id,
                    title="Other agent private follow-up",
                    due_on=date.today(),
                ),
                DataSourceCoverage(
                    source="zillow",
                    series_code="coverage",
                    geography="national",
                    cadence="monthly",
                    license_label="Public",
                    status=CoverageStatus.AVAILABLE,
                ),
                DataSourceCoverage(
                    source="fhfa",
                    series_code="coverage",
                    geography="national",
                    cadence="monthly/quarterly",
                    license_label="Public",
                    status=CoverageStatus.PARTIAL,
                    warning="National only.",
                ),
            ]
        )
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        response = client.get("/")
        assert response.status_code == 200
        assert b"AGENT COMMAND CENTER" in response.data
        assert b"Agent overdue follow-up" in response.data
        assert b"Other agent private follow-up" not in response.data
        assert b"Command client" in response.data
        assert b"Active client matters" in response.data
        assert b"Market data readiness" in response.data
        assert b"1/9" in response.data
        assert b"Needs attention" in response.data
        db.drop_all()


def test_dashboard_guides_a_new_agent_then_hides_onboarding_after_the_core_workflow_exists():
    from app import create_app
    from app.extensions import db
    from app.models import (
        BuyBox,
        ClientMatter,
        ClientMatterStage,
        Listing,
        Region,
        RegionLevel,
        SavedArea,
        SavedAreaStatus,
        User,
    )

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="new-dashboard-agent@example.com")
        db.session.add(agent)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        empty_workspace = client.get("/")
        assert empty_workspace.status_code == 200
        assert b"Build your first private decision workflow" in empty_workspace.data
        assert b"Create criteria" in empty_workspace.data
        assert b"Explore markets" in empty_workspace.data
        assert b"Add client matter" in empty_workspace.data
        assert b"Add property" in empty_workspace.data

        region = Region(zillow_region_id=9944, region_level=RegionLevel.METRO, name="Onboarding Metro")
        db.session.add_all(
            [
                region,
                BuyBox(
                    user_id=agent.id,
                    name="Onboarding criteria",
                    property_types=[],
                    down_payment_pct=25,
                    interest_rate_pct=6.5,
                    loan_term_years=30,
                    vacancy_rate_pct=5,
                ),
                ClientMatter(
                    user_id=agent.id,
                    display_name="Onboarding client",
                    stage=ClientMatterStage.ACTIVE,
                ),
                Listing(
                    user_id=agent.id,
                    address_line1="1 Onboarding Ave",
                    city="San Diego",
                    state="CA",
                    list_price=500000,
                ),
            ]
        )
        db.session.flush()
        db.session.add(
            SavedArea(
                user_id=agent.id,
                region_id=region.id,
                status=SavedAreaStatus.RESEARCHING,
            )
        )
        db.session.commit()

        established_workspace = client.get("/")
        assert established_workspace.status_code == 200
        assert b"Build your first private decision workflow" not in established_workspace.data
        db.drop_all()
