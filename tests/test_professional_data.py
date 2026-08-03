from datetime import date

import pandas as pd


def test_public_extract_maps_county_rows_to_dated_market_factors():
    from app import create_app
    from app.extensions import db
    from app.models import FactorSource, Region, RegionLevel
    from app.services.data_sources.professional import _SOURCE_SPECS, _factor_rows

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        county = Region(
            zillow_region_id=60073,
            region_level=RegionLevel.COUNTY,
            name="San Diego County, CA",
            state_abbr="CA",
            state_fips="06",
            county_fips="073",
            fips="06073",
        )
        db.session.add(county)
        db.session.commit()
        frame = pd.DataFrame(
            [{"county_fips": "06073", "as_of_date": "2025-01-31", "permits_total": "42"}]
        )
        rows, region_ids, latest = _factor_rows(frame, _SOURCE_SPECS["bps"])
        assert rows == [
            {
                "region_id": county.id,
                "source": FactorSource.BPS,
                "series_code": "BPS_PERMITS_TOTAL",
                "as_of_date": date(2025, 1, 31),
                "value": 42.0,
                "unit": "units",
            }
        ]
        assert region_ids == {county.id}
        assert latest == date(2025, 1, 31)
        db.drop_all()


def test_public_context_uses_conservative_source_publication_lags():
    from app.ml.features import PUBLIC_SOURCE_PUBLISH_LAG_DAYS

    assert PUBLIC_SOURCE_PUBLISH_LAG_DAYS["BPS_PERMITS_TOTAL"] >= 30
    assert PUBLIC_SOURCE_PUBLISH_LAG_DAYS["FHFA_HPI"] >= 30
    assert PUBLIC_SOURCE_PUBLISH_LAG_DAYS["HMDA_APPLICATIONS"] >= 365
    assert PUBLIC_SOURCE_PUBLISH_LAG_DAYS["FEMA_RISK_SCORE"] >= 365


def test_public_context_never_joins_an_observation_before_its_publication_lag():
    from app import create_app
    from app.extensions import db
    from app.ml.features import _attach_public_market_context
    from app.models import FactorSource, MarketFactor, Region, RegionLevel

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        region = Region(zillow_region_id=1, region_level=RegionLevel.COUNTY, name="Test County")
        db.session.add(region)
        db.session.flush()
        db.session.add(
            MarketFactor(
                region_id=region.id,
                source=FactorSource.BPS,
                series_code="BPS_PERMITS_TOTAL",
                as_of_date=date(2025, 1, 1),
                value=10,
                unit="units",
            )
        )
        db.session.commit()
        features = pd.DataFrame(
            {
                "region_id": [region.id, region.id],
                "as_of_date": pd.to_datetime(["2025-01-31", "2025-02-20"]),
            }
        )
        attached = _attach_public_market_context(features)
        assert pd.isna(attached.iloc[0]["bps_permits_total"])
        assert attached.iloc[1]["bps_permits_total"] == 10
        db.drop_all()


def test_parcel_adapter_discards_owner_fields():
    from app import create_app
    from app.extensions import db
    from app.models import ParcelSource
    from app.services.data_sources.parcels import _upsert_parcel

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        parcel = _upsert_parcel(
            county="san_diego",
            source=ParcelSource.SAN_DIEGO_GIS,
            parcel_number="123-456-78",
            endpoint="https://official.example/gis",
            fields={"parcel": "APN", "address": "SITUS", "zoning": "ZONE"},
            raw={"APN": "123-456-78", "SITUS": "1 Test St", "ZONE": "R-1", "OWNER_NAME": "Never keep"},
            geometry={"rings": [[[-117.2, 32.7], [-117.0, 32.9], [-117.1, 32.8]]]},
        )
        db.session.commit()
        assert parcel.situs_address == "1 Test St"
        assert parcel.attributes == {}
        assert "OWNER_NAME" not in parcel.attributes
        assert parcel.geometry["rings"]
        assert parcel.latitude == 32.8
        assert parcel.longitude == -117.1
        db.drop_all()


def test_orange_county_is_explicitly_availability_only():
    from app import create_app
    from app.extensions import db
    from app.services.data_sources.parcels import COUNTY_ORANGE, lookup

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        result = lookup(COUNTY_ORANGE, "123 Main St")
        assert result.availability_only
        assert not result.records
        assert "does not expose" in result.warning
        db.drop_all()


def test_san_diego_and_los_angeles_lookup_normalize_only_safe_official_fields(monkeypatch):
    from app import create_app
    from app.extensions import db
    from app.services.data_sources import parcels

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_get(url, params, timeout):
        if not url.endswith("/query"):
            return FakeResponse(
                {
                    "fields": [
                        {"name": "APN", "alias": "APN"},
                        {"name": "SITUS", "alias": "Situs Address"},
                        {"name": "ZONE", "alias": "Zoning"},
                        {"name": "OWNER", "alias": "Owner Name"},
                        {"name": "OWN_ZIP", "alias": "Owner ZIP"},
                        {"name": "SITUS_ZIP", "alias": "Situs ZIP"},
                    ]
                }
            )
        return FakeResponse(
            {
                "features": [
                    {
                        "attributes": {
                            "APN": "123-456-78",
                            "SITUS": "1 Public Way",
                            "ZONE": "R-1",
                            "OWNER": "Must not persist",
                            "OWN_ZIP": "90210",
                            "SITUS_ZIP": "92101",
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(parcels.requests, "get", fake_get)
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        san_diego = parcels.lookup(parcels.COUNTY_SAN_DIEGO, "123")
        los_angeles = parcels.lookup(parcels.COUNTY_LOS_ANGELES, "123")
        assert san_diego.records[0].zoning == "R-1"
        assert san_diego.records[0].postal_code == "92101"
        assert los_angeles.records[0].situs_address == "1 Public Way"
        assert san_diego.records[0].attributes == {}
        assert los_angeles.records[0].attributes == {}
        db.drop_all()


def test_los_angeles_sales_layer_keeps_only_public_transaction_facts(monkeypatch):
    from app import create_app
    from app.extensions import db
    from app.models import ParcelRecord, ParcelSource
    from app.services.data_sources import parcels

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_get(url, params, timeout):
        if not url.endswith("/query"):
            return FakeResponse(
                {
                    "fields": [
                        {"name": "AIN", "alias": "AIN"},
                        {"name": "SALEDATE", "alias": "Sale Date"},
                        {"name": "SALEPRICE", "alias": "Sale Price"},
                        {"name": "OWNER", "alias": "Owner Name"},
                    ]
                }
            )
        return FakeResponse(
            {
                "features": [
                    {
                        "attributes": {
                            "AIN": "1234567890",
                            "SALEDATE": "2025-01-15",
                            "SALEPRICE": "750000",
                            "OWNER": "Must not persist",
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(parcels.requests, "get", fake_get)
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        parcel = ParcelRecord(
            county=parcels.COUNTY_LOS_ANGELES,
            source=ParcelSource.LOS_ANGELES_GIS,
            parcel_number="1234567890",
            source_url="https://official.example/parcel",
        )
        db.session.add(parcel)
        db.session.commit()
        parcels._fetch_los_angeles_sales([parcel])
        assert len(parcel.transactions) == 1
        transaction = parcel.transactions[0]
        assert transaction.transaction_date == date(2025, 1, 15)
        assert float(transaction.sale_price) == 750000
        assert transaction.attributes == {}
        db.drop_all()


def test_data_coverage_page_renders_authenticated_source_statuses():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        user = User(email="coverage@example.com", display_name="Coverage")
        user.set_password("a-safe-password")
        db.session.add(user)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        response = client.get("/intelligence/coverage")
        assert response.status_code == 200
        assert b"Data coverage" in response.data
        assert b"BPS" in response.data
        property_page = client.get("/intelligence/properties?county=orange&q=123+Main+St")
        assert property_page.status_code == 200
        assert b"does not expose a supported public parcel API" in property_page.data
        db.drop_all()


def test_property_research_page_never_renders_global_cached_lookup_history():
    from app import create_app
    from app.extensions import db
    from app.models import ParcelRecord, ParcelSource, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        first = User(email="parcel-first@example.com")
        second = User(email="parcel-second@example.com")
        db.session.add_all([first, second])
        db.session.add(
            ParcelRecord(
                county="san_diego",
                source=ParcelSource.SAN_DIEGO_GIS,
                parcel_number="PRIVATE-APN-1",
                situs_address="123 Confidential Research Avenue",
                source_url="https://official.example/gis",
            )
        )
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(second.id)
            session["_fresh"] = True
        page = client.get("/intelligence/properties?county=san_diego")
        assert page.status_code == 200
        assert b"123 Confidential Research Avenue" not in page.data
        assert b"Recently retrieved public parcels" not in page.data
        db.drop_all()
