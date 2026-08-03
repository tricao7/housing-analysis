"""Authenticated data-coverage and public parcel-research workflows."""

from flask import abort, jsonify, render_template, request
from flask_login import login_required

from app.blueprints.intelligence import bp
from app.extensions import db
from app.models import DataSourceCoverage
from app.services.data_sources.parcels import COUNTY_LABELS, lookup
from app.services.data_sources.provenance import seed_expected_sources


@bp.get("/coverage")
@login_required
def coverage():
    seed_expected_sources()
    records = db.session.execute(
        db.select(DataSourceCoverage).order_by(DataSourceCoverage.source, DataSourceCoverage.geography)
    ).scalars().all()
    return render_template("intelligence/coverage.html", records=records)


@bp.get("/coverage.json")
@login_required
def coverage_json():
    seed_expected_sources()
    records = db.session.execute(db.select(DataSourceCoverage)).scalars().all()
    return jsonify(
        [
            {
                "source": record.source,
                "series": record.series_code,
                "geography": record.geography,
                "status": record.status.value,
                "cadence": record.cadence,
                "latest_observation": record.latest_observation_date.isoformat()
                if record.latest_observation_date
                else None,
                "warning": record.warning,
                "source_url": record.source_url,
            }
            for record in records
        ]
    )


@bp.get("/properties")
@login_required
def properties():
    county = request.args.get("county", "san_diego")
    query = request.args.get("q", "").strip()
    lookup_result = None
    if query:
        try:
            lookup_result = lookup(county, query)
        except ValueError as error:
            abort(400, str(error))
    return render_template(
        "intelligence/properties.html",
        counties=COUNTY_LABELS,
        county=county,
        query=query,
        lookup_result=lookup_result,
    )


@bp.get("/properties/lookup.json")
@login_required
def properties_json():
    county = request.args.get("county", "san_diego")
    query = request.args.get("q", "").strip()
    try:
        result = lookup(county, query)
    except ValueError as error:
        abort(400, str(error))
    return jsonify(
        {
            "county": result.county,
            "availability_only": result.availability_only,
            "warning": result.warning,
            "source_url": result.source_url,
            "records": [
                {
                    "parcel_number": parcel.parcel_number,
                    "address": parcel.situs_address,
                    "city": parcel.city,
                    "postal_code": parcel.postal_code,
                    "land_use": parcel.land_use,
                    "zoning": parcel.zoning,
                    "latitude": parcel.latitude,
                    "longitude": parcel.longitude,
                    "source_url": parcel.source_url,
                    "observed_at": parcel.observed_at.isoformat() if parcel.observed_at else None,
                }
                for parcel in result.records
            ],
        }
    )
