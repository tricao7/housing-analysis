from datetime import date

import pandas as pd

from app.services.area_intelligence import _clamp


def test_chronological_split_embargoes_unobserved_label_outcomes():
    from app.ml.features import LABEL_COLUMN
    from app.ml.train import _chronological_split

    dates = pd.date_range("2020-01-31", periods=36, freq="ME")
    frame = pd.DataFrame({"as_of_date": dates, LABEL_COLUMN: [0.01] * len(dates)})
    train, test = _chronological_split(frame)

    assert train["as_of_date"].max() <= test["as_of_date"].min() - pd.DateOffset(months=12)


def test_walk_forward_training_rows_end_before_prediction_outcome_is_known():
    from app.services.backtesting import _training_rows_for_origin

    dates = pd.date_range("2020-01-31", periods=36, freq="ME")
    frame = pd.DataFrame({"as_of_date": dates, "region_id": 1})
    origin = pd.Timestamp("2022-06-30")
    train = _training_rows_for_origin(frame, origin)

    assert train["as_of_date"].max() <= origin - pd.DateOffset(months=12)


def test_listing_forecast_deployment_gate_requires_backtest_to_beat_baseline():
    from app.services.backtesting import latest_backtest_beats_baseline
    from app import create_app
    from app.extensions import db
    from app.models import AppreciationBacktestRun, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="backtest-gate@example.com", display_name="Backtest")
        user.set_password("a-safe-password")
        db.session.add_all(
            [
                user,
                AppreciationBacktestRun(
                    model_version="test",
                    model_type="RandomForestRegressor",
                    horizon_months=12,
                    evaluation_start=date(2024, 1, 1),
                    evaluation_end=date(2024, 12, 31),
                    sample_count=1,
                    mae=0.05,
                    baseline_mae=0.04,
                    directional_accuracy=0.5,
                ),
            ]
        )
        db.session.commit()
        assert not latest_backtest_beats_baseline()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        response = client.get("/backtests/")
        assert response.status_code == 200
        assert b"Forecast signal withheld" in response.data
        db.drop_all()


def test_historical_listing_uses_a_point_in_time_backtest(monkeypatch):
    from types import SimpleNamespace

    from app.ml.features import LABEL_COLUMN
    from app.services import backtesting

    listing = SimpleNamespace(listed_on=date(2024, 1, 1))
    region = object()
    row = pd.Series({LABEL_COLUMN: 0.03})
    expected = object()
    monkeypatch.setattr(backtesting, "_listing_region", lambda value: region)
    monkeypatch.setattr(backtesting, "_forecast_feature_row", lambda *args: row)
    monkeypatch.setattr(
        backtesting, "_backtest_historical_listing", lambda *args: expected
    )

    assert backtesting.forecast_listing(listing) is expected


def test_score_is_bounded():
    assert _clamp(-1) == 0
    assert _clamp(101) == 100
    assert _clamp(48.5) == 48.5


def test_registration_creates_a_private_workspace():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        response = app.test_client().post(
            "/auth/register",
            data={
                "display_name": "Researcher",
                "email": "researcher@example.com",
                "password": "a-safe-password",
            },
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert db.session.scalar(db.select(User).where(User.email == "researcher@example.com"))
        db.drop_all()


def test_snapshot_records_evidence_and_missing_inputs():
    from app import create_app
    from app.extensions import db
    from app.models import FactorSource, MarketFactor, Region, RegionLevel
    from app.services.area_intelligence import build_snapshot

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        country = Region(zillow_region_id=1, region_level=RegionLevel.COUNTRY, name="United States")
        state = Region(
            zillow_region_id=2, region_level=RegionLevel.STATE, name="Texas", state_abbr="TX"
        )
        metro = Region(
            zillow_region_id=3, region_level=RegionLevel.METRO, name="Austin", state_abbr="TX"
        )
        db.session.add_all([country, state, metro])
        db.session.flush()
        observations = []
        for month in range(1, 14):
            as_of = date(2024 if month <= 12 else 2025, month if month <= 12 else 1, 1)
            observations.extend(
                [
                    MarketFactor(region_id=metro.id, source=FactorSource.ZILLOW, series_code="ZHVI", as_of_date=as_of, value=300_000 + month * 3_000, unit="usd"),
                    MarketFactor(region_id=metro.id, source=FactorSource.ZILLOW, series_code="ZORI", as_of_date=as_of, value=1_900 + month * 10, unit="usd"),
                ]
            )
        observations.extend(
            [
                MarketFactor(region_id=state.id, source=FactorSource.CENSUS, series_code="MEDIAN_HOUSEHOLD_INCOME", as_of_date=date(2024, 12, 31), value=80_000, unit="usd"),
                MarketFactor(region_id=state.id, source=FactorSource.FRED, series_code="TXUR", as_of_date=date(2025, 1, 1), value=4.0, unit="percent"),
                MarketFactor(region_id=country.id, source=FactorSource.FRED, series_code="MORTGAGE30US", as_of_date=date(2025, 1, 1), value=6.5, unit="percent"),
            ]
        )
        db.session.add_all(observations)
        db.session.commit()
        snapshot = build_snapshot(metro)
        assert snapshot is not None
        assert snapshot.evidence
        assert snapshot.confidence_score > 0
        assert "median household income" not in snapshot.missing_inputs
        db.drop_all()


def test_metro_page_links_to_child_zip_regions():
    from app import create_app
    from app.extensions import db
    from app.models import Region, RegionLevel, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        metro = Region(
            zillow_region_id=10,
            region_level=RegionLevel.METRO,
            name="Austin-Round Rock, TX",
            state_abbr="TX",
        )
        db.session.add(metro)
        db.session.flush()
        db.session.add(
            Region(
                zillow_region_id=11,
                region_level=RegionLevel.ZIP,
                name="78701",
                state_abbr="TX",
                parent_region_id=metro.id,
            )
        )
        user = User(
            email="drilldown@example.com", display_name="Drilldown"
        )
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        login = client.post(
            "/auth/login",
            data={"email": user.email, "password": "a-safe-password"},
            follow_redirects=False,
        )
        assert login.status_code == 302
        response = client.get(f"/markets/{metro.id}")
        assert response.status_code == 200
        assert b"78701" in response.data
        db.drop_all()


def test_workspace_shows_latest_refresh_status():
    from app import create_app
    from app.extensions import db
    from app.models import DataRefreshRun, RefreshStatus, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="status@example.com", display_name="Status")
        user.set_password("a-safe-password")
        db.session.add_all(
            [
                user,
                DataRefreshRun(
                    status=RefreshStatus.SUCCEEDED,
                    sources={"zillow": {"status": "succeeded"}},
                ),
            ]
        )
        db.session.commit()
        client = app.test_client()
        client.post(
            "/auth/login",
            data={"email": user.email, "password": "a-safe-password"},
        )
        response = client.get("/")
        assert response.status_code == 200
        assert b"Data refresh succeeded" in response.data
        db.drop_all()


def test_zillow_factor_rows_accept_a_bounded_date_slice():
    from app.services.data_sources.zillow import _build_market_factor_rows

    frame = pd.DataFrame(
        {
            "RegionID": [100],
            "RegionName": ["78701"],
            "2024-01-31": [300_000],
            "2024-02-29": [303_000],
        }
    )
    rows = _build_market_factor_rows(frame, {100: 7}, "ZHVI")
    assert len(rows) == 2
    assert all(row["region_id"] == 7 for row in rows)
    assert all(row["series_code"] == "ZHVI" for row in rows)
