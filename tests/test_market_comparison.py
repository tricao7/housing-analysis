"""Tests for bounded, like-for-like market comparison."""

from datetime import date


def _seed_comparable_markets(db):
    from app.models import FactorSource, MarketFactor, Region, RegionLevel

    country = Region(zillow_region_id=9000, region_level=RegionLevel.COUNTRY, name="United States")
    state = Region(zillow_region_id=9001, region_level=RegionLevel.STATE, name="Texas", state_abbr="TX")
    first = Region(zillow_region_id=9002, region_level=RegionLevel.METRO, name="Austin", state_abbr="TX")
    second = Region(zillow_region_id=9003, region_level=RegionLevel.METRO, name="Dallas", state_abbr="TX")
    db.session.add_all([country, state, first, second])
    db.session.flush()
    factors = [
        MarketFactor(region_id=state.id, source=FactorSource.CENSUS, series_code="MEDIAN_HOUSEHOLD_INCOME", as_of_date=date(2025, 1, 1), value=80000, unit="usd"),
        MarketFactor(region_id=state.id, source=FactorSource.FRED, series_code="TXUR", as_of_date=date(2025, 1, 1), value=4, unit="percent"),
        MarketFactor(region_id=country.id, source=FactorSource.FRED, series_code="MORTGAGE30US", as_of_date=date(2025, 1, 1), value=6.5, unit="percent"),
    ]
    for region, start in ((first, 300000), (second, 350000)):
        for month in range(1, 14):
            as_of = date(2024 if month <= 12 else 2025, month if month <= 12 else 1, 1)
            factors.extend(
                [
                    MarketFactor(region_id=region.id, source=FactorSource.ZILLOW, series_code="ZHVI", as_of_date=as_of, value=start + month * 3000, unit="usd"),
                    MarketFactor(region_id=region.id, source=FactorSource.ZILLOW, series_code="ZORI", as_of_date=as_of, value=1800 + month * 10, unit="usd"),
                ]
            )
    db.session.add_all(factors)
    return first, second, state


def test_authenticated_user_can_compare_like_for_like_markets_with_confidence_and_missing_data():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        first, second, _ = _seed_comparable_markets(db)
        user = User(email="compare@example.com", display_name="Compare")
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        client.post("/auth/login", data={"email": user.email, "password": "a-safe-password"})
        response = client.get(f"/markets/compare?region_id={first.id}&region_id={second.id}")
        assert response.status_code == 200
        assert b"Compare Metro markets" in response.data
        assert b"Austin" in response.data
        assert b"Dallas" in response.data
        assert b"Confidence" in response.data
        assert b"Missing inputs" in response.data
        db.drop_all()


def test_market_comparison_rejects_mixed_levels_and_invalid_selection_count():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        first, second, state = _seed_comparable_markets(db)
        user = User(email="compare-bounds@example.com", display_name="Compare")
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        client.post("/auth/login", data={"email": user.email, "password": "a-safe-password"})
        assert client.get(f"/markets/compare?region_id={first.id}").status_code == 400
        assert client.get(f"/markets/compare?region_id={first.id}&region_id={state.id}").status_code == 400
        assert client.get(
            f"/markets/compare?region_id={first.id}&region_id={second.id}&region_id={state.id}&region_id=999&region_id=998"
        ).status_code == 400
        db.drop_all()
