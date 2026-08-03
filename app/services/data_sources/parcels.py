"""Official county GIS parcel lookup with strict field allowlists and no portal scraping."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import requests
from flask import current_app

from app.extensions import db
from app.models import CoverageStatus, ParcelRecord, ParcelSource, PropertyTransaction
from app.services.data_sources.provenance import record_coverage

COUNTY_SAN_DIEGO = "san_diego"
COUNTY_LOS_ANGELES = "los_angeles"
COUNTY_ORANGE = "orange"

COUNTY_LABELS = {
    COUNTY_SAN_DIEGO: "San Diego County, CA",
    COUNTY_LOS_ANGELES: "Los Angeles County, CA",
    COUNTY_ORANGE: "Orange County, CA",
}

_SAFE_FIELD_HINTS = {
    "parcel": ("apn", "ain", "parcel", "parcelid", "parcel_id"),
    "address": ("situs_address", "site_address", "property_address", "address", "addr", "situs"),
    "city": ("city", "municipality"),
    "zip": ("zip", "postal"),
    "land_use": ("land_use", "use_code", "use", "property_use"),
    "zoning": ("zoning", "zone"),
}
_BLOCKED_FIELD_MARKERS = ("owner", "own_", "own ", "ownaddr", "ownzip", "mail", "contact", "phone", "email")
_SAFE_TRANSACTION_HINTS = {
    "reference": ("document", "instrument", "recording", "sale_id", "transaction"),
    "sale_date": ("sale_date", "transfer_date", "recording_date", "document_date"),
    "sale_price": ("sale_price", "transfer_price", "consideration", "price"),
    "document_type": ("document_type", "deed_type", "transfer_type"),
}


@dataclass
class ParcelLookup:
    county: str
    query: str
    records: list[ParcelRecord]
    availability_only: bool = False
    warning: str | None = None
    source_url: str | None = None


def lookup(county: str, query: str) -> ParcelLookup:
    """Search a documented public GIS endpoint by APN or address and persist safe fields only."""
    cleaned = query.strip()
    if county not in COUNTY_LABELS:
        raise ValueError("Select a supported county.")
    if len(cleaned) < 3:
        raise ValueError("Enter at least three characters of an address or parcel number.")
    if county == COUNTY_ORANGE:
        message = "Orange County does not expose a supported public parcel API. Use the official county portal."
        record_coverage(
            "orange_county",
            geography=COUNTY_LABELS[county],
            status=CoverageStatus.UNAVAILABLE,
            warning=message,
        )
        return ParcelLookup(
            county, cleaned, [], True, message,
            "https://www.ocassessor.gov/page/property-information-and-parcel-maps",
        )

    source, endpoint, coverage_name = _endpoint_for(county)
    try:
        fields = _field_map(endpoint)
        records = _fetch_and_persist(county, source, endpoint, fields, cleaned)
    except requests.RequestException as error:
        message = f"The official county GIS service could not be reached: {error}"
        record_coverage(
            coverage_name,
            geography=COUNTY_LABELS[county],
            status=CoverageStatus.ERROR,
            warning=message,
            source_url=endpoint,
        )
        return ParcelLookup(county, cleaned, [], warning=message, source_url=endpoint)
    except ValueError as error:
        message = str(error)
        record_coverage(
            coverage_name,
            geography=COUNTY_LABELS[county],
            status=CoverageStatus.PARTIAL,
            warning=message,
            source_url=endpoint,
        )
        return ParcelLookup(county, cleaned, [], warning=message, source_url=endpoint)

    record_coverage(
        coverage_name,
        geography=COUNTY_LABELS[county],
        status=CoverageStatus.AVAILABLE,
        latest_observation_date=date.today(),
        region_count=len(records),
        warning=None if records else "No public parcel matched this query.",
        source_url=endpoint,
    )
    if county == COUNTY_LOS_ANGELES and records:
        try:
            _fetch_los_angeles_sales(records)
        except (requests.RequestException, ValueError):
            # A parcel result remains useful even when the separate public sales layer is down.
            pass
    return ParcelLookup(county, cleaned, records, source_url=endpoint)


def _endpoint_for(county: str) -> tuple[ParcelSource, str, str]:
    if county == COUNTY_SAN_DIEGO:
        return (
            ParcelSource.SAN_DIEGO_GIS,
            current_app.config["SAN_DIEGO_PARCEL_SERVICE_URL"],
            "san_diego_gis",
        )
    return (
        ParcelSource.LOS_ANGELES_GIS,
        current_app.config["LOS_ANGELES_PARCEL_SERVICE_URL"],
        "los_angeles_gis",
    )


def _field_map(endpoint: str) -> dict[str, str]:
    metadata = requests.get(endpoint, params={"f": "json"}, timeout=20)
    metadata.raise_for_status()
    payload = metadata.json()
    fields = payload.get("fields", [])
    resolved: dict[str, str] = {}
    for safe_name, hints in _SAFE_FIELD_HINTS.items():
        for field in fields:
            raw = str(field.get("name", ""))
            alias = str(field.get("alias", ""))
            if _is_blocked_field(raw, alias):
                continue
            normalized = _normalized_field_name(raw, alias)
            if any(_normalized_hint(hint) in normalized for hint in hints):
                resolved[safe_name] = raw
                break
    if "parcel" not in resolved:
        raise ValueError("The official GIS layer does not expose a parcel identifier for safe lookup.")
    return resolved


def _fetch_and_persist(
    county: str, source: ParcelSource, endpoint: str, fields: dict[str, str], query: str
) -> list[ParcelRecord]:
    parcel_field = fields["parcel"]
    address_field = fields.get("address")
    escaped = query.upper().replace("'", "''")
    clauses = [f"UPPER({parcel_field}) LIKE '%{escaped}%'"]
    if address_field:
        clauses.append(f"UPPER({address_field}) LIKE '%{escaped}%'")
    response = requests.get(
        f"{endpoint.rstrip('/')}/query",
        params={
            "f": "json",
            "where": " OR ".join(clauses),
            "outFields": ",".join(fields.values()),
            "returnGeometry": "true",
            "outSR": 4326,
            "resultRecordCount": 25,
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise ValueError(f"Official GIS query was rejected: {payload['error'].get('message', 'unknown error')}")
    records: list[ParcelRecord] = []
    for feature in payload.get("features", []):
        attributes = feature.get("attributes") or {}
        parcel_number = _text(attributes.get(parcel_field))
        if not parcel_number:
            continue
        record = _upsert_parcel(
            county=county,
            source=source,
            parcel_number=parcel_number,
            endpoint=endpoint,
            fields=fields,
            raw=attributes,
            geometry=feature.get("geometry"),
        )
        records.append(record)
    db.session.commit()
    return records


def _upsert_parcel(
    *,
    county: str,
    source: ParcelSource,
    parcel_number: str,
    endpoint: str,
    fields: dict[str, str],
    raw: dict,
    geometry: dict | None = None,
) -> ParcelRecord:
    record = db.session.scalar(
        db.select(ParcelRecord).where(
            ParcelRecord.county == county, ParcelRecord.parcel_number == parcel_number
        )
    )
    record = record or ParcelRecord(
        county=county, source=source, parcel_number=parcel_number, source_url=endpoint
    )
    record.source = source
    record.source_url = endpoint
    record.observed_at = date.today()
    record.situs_address = _text(raw.get(fields.get("address", "")))
    record.city = _text(raw.get(fields.get("city", "")))
    record.postal_code = _text(raw.get(fields.get("zip", "")))
    record.land_use = _text(raw.get(fields.get("land_use", "")))
    record.zoning = _text(raw.get(fields.get("zoning", "")))
    record.geometry = geometry
    record.latitude, record.longitude = _centroid(geometry)
    # Only explicitly resolved non-PII, public GIS fields are retained; never keep owner fields.
    record.attributes = {
        name: _text(raw.get(field))
        for name, field in fields.items()
        if name not in {"parcel", "address", "city", "zip", "land_use", "zoning"}
        and _text(raw.get(field))
    }
    if record.id is None:
        db.session.add(record)
    return record


def _fetch_los_angeles_sales(parcels: list[ParcelRecord]) -> None:
    """Attach only public sale-date/price/document fields exposed by LA's sales map service."""
    endpoint = current_app.config["LOS_ANGELES_SALES_SERVICE_URL"]
    try:
        parcel_fields = _field_map(endpoint)
        transaction_fields = _transaction_field_map(endpoint)
    except (requests.RequestException, ValueError):
        return
    parcel_field = parcel_fields["parcel"]
    for parcel in parcels:
        escaped = parcel.parcel_number.upper().replace("'", "''")
        response = requests.get(
            f"{endpoint.rstrip('/')}/query",
            params={
                "f": "json",
                "where": f"UPPER({parcel_field}) = '{escaped}'",
                "outFields": ",".join([parcel_field] + list(transaction_fields.values())),
                "returnGeometry": "false",
                "resultRecordCount": 25,
            },
            timeout=30,
        )
        response.raise_for_status()
        for feature in response.json().get("features", []):
            raw = feature.get("attributes") or {}
            reference = _text(raw.get(transaction_fields.get("reference", "")))
            if not reference:
                # The documented LA sales layer exposes no transaction identifier. Its
                # APN/date/price combination is a reproducible public source reference.
                reference = _sale_reference(parcel.parcel_number, raw, transaction_fields)
            if not reference:
                continue
            transaction = db.session.scalar(
                db.select(PropertyTransaction).where(
                    PropertyTransaction.parcel_id == parcel.id,
                    PropertyTransaction.source_reference == reference,
                )
            ) or PropertyTransaction(
                parcel_id=parcel.id, source_reference=reference, source_url=endpoint
            )
            transaction.transaction_date = _date_value(raw.get(transaction_fields.get("sale_date", "")))
            transaction.sale_price = _number_value(raw.get(transaction_fields.get("sale_price", "")))
            transaction.document_type = _text(raw.get(transaction_fields.get("document_type", "")))
            transaction.source_url = endpoint
            transaction.attributes = {}
            if transaction.id is None:
                db.session.add(transaction)
    db.session.commit()


def _transaction_field_map(endpoint: str) -> dict[str, str]:
    metadata = requests.get(endpoint, params={"f": "json"}, timeout=20)
    metadata.raise_for_status()
    resolved: dict[str, str] = {}
    for safe_name, hints in _SAFE_TRANSACTION_HINTS.items():
        for field in metadata.json().get("fields", []):
            raw = str(field.get("name", ""))
            alias = str(field.get("alias", ""))
            normalized = _normalized_field_name(raw, alias)
            if any(_normalized_hint(hint) in normalized for hint in hints):
                resolved[safe_name] = raw
                break
    return resolved


def _text(value) -> str | None:
    if value in (None, ""):
        return None
    return str(value).strip() or None


def _date_value(value) -> date | None:
    try:
        from pandas import Timestamp

        if value in (None, ""):
            return None
        # ArcGIS commonly returns date fields as milliseconds since the Unix epoch.
        if isinstance(value, (int, float)) and abs(value) > 10_000_000_000:
            return Timestamp(value, unit="ms").date()
        return Timestamp(value).date()
    except (TypeError, ValueError):
        return None


def _number_value(value) -> float | None:
    try:
        return float(str(value).replace(",", "")) if value not in (None, "") else None
    except ValueError:
        return None


def _normalized_field_name(raw: str, alias: str) -> str:
    return "".join(character for character in f"{raw}{alias}".lower() if character.isalnum())


def _normalized_hint(hint: str) -> str:
    return "".join(character for character in hint.lower() if character.isalnum())


def _is_blocked_field(raw: str, alias: str) -> bool:
    label = f"{raw} {alias}".lower()
    return any(marker in label for marker in _BLOCKED_FIELD_MARKERS)


def _sale_reference(parcel_number: str, raw: dict, fields: dict[str, str]) -> str | None:
    """Create a source-stable identifier only from official public sales fields."""
    sale_date = _text(raw.get(fields.get("sale_date", "")))
    sale_price = _text(raw.get(fields.get("sale_price", "")))
    if not sale_date and not sale_price:
        return None
    return f"{parcel_number}:{sale_date or 'undated'}:{sale_price or 'unpriced'}"


def _centroid(geometry: dict | None) -> tuple[float | None, float | None]:
    """Return a WGS84 map centroid for public point or polygon geometries."""
    if not geometry:
        return None, None
    if geometry.get("x") is not None and geometry.get("y") is not None:
        return float(geometry["y"]), float(geometry["x"])
    coordinates = [
        point
        for ring in geometry.get("rings", [])
        for point in ring
        if isinstance(point, list) and len(point) >= 2
    ]
    if not coordinates:
        return None, None
    longitudes = [float(point[0]) for point in coordinates]
    latitudes = [float(point[1]) for point in coordinates]
    return (min(latitudes) + max(latitudes)) / 2, (min(longitudes) + max(longitudes)) / 2
