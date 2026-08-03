"""Regression tests for private, conservative agent rental-comparable workflows."""

import io
from datetime import date, timedelta
from decimal import Decimal

import pytest


def _listing(**overrides):
    from app.models import Listing

    values = {
        "user_id": 1,
        "address_line1": "100 Subject Ave",
        "city": "San Diego",
        "state": "CA",
        "list_price": Decimal("850000"),
        "property_type": "Single Family",
        "bedrooms": 3,
        "bathrooms": 2,
        "square_feet": 1500,
    }
    values.update(overrides)
    return Listing(**values)


def _comp(**overrides):
    from app.models import RentalComparable

    values = {
        "user_id": 1,
        "listing_id": 1,
        "address_label": "101 Comp Ave",
        "city": "San Diego",
        "state": "CA",
        "property_type": "single family",
        "bedrooms": 3,
        "bathrooms": 2,
        "square_feet": 1550,
        "monthly_rent": Decimal("4200"),
        "observed_on": date(2026, 8, 1),
        "source_label": "Agent verified public listing",
    }
    values.update(overrides)
    return RentalComparable(**values)


def test_rent_comp_summary_uses_only_recent_like_for_like_comps():
    from app.services.rent_comps import summarize_rent_comps

    listing = _listing()
    comps = [
        _comp(id=1, monthly_rent=Decimal("4000")),
        _comp(id=2, monthly_rent=Decimal("4200"), square_feet=1450),
        _comp(id=3, monthly_rent=Decimal("4400"), square_feet=1600),
        _comp(id=4, monthly_rent=Decimal("9000"), bedrooms=4),
        _comp(id=5, monthly_rent=Decimal("8000"), observed_on=date(2025, 1, 1)),
    ]

    summary = summarize_rent_comps(listing, comps, as_of=date(2026, 8, 2))

    assert summary.total_count == 5
    assert summary.fresh_count == 4
    assert summary.matched_count == 3
    assert summary.matching_ids == (1, 2, 3)
    assert summary.suggested_monthly_rent == Decimal("4200.00")
    assert summary.low_monthly_rent == Decimal("4000.00")
    assert summary.high_monthly_rent == Decimal("4400.00")


def test_rent_comp_summary_suppresses_estimate_when_evidence_or_subject_data_is_weak():
    from app.services.rent_comps import summarize_rent_comps

    unsupported = summarize_rent_comps(
        _listing(), [_comp(id=1), _comp(id=2)], as_of=date(2026, 8, 2)
    )
    assert unsupported.suggested_monthly_rent is None
    assert "Need 3 recent matching" in unsupported.reason

    subject_missing = summarize_rent_comps(
        _listing(square_feet=None), [_comp(id=1), _comp(id=2), _comp(id=3)], as_of=date(2026, 8, 2)
    )
    assert subject_missing.suggested_monthly_rent is None
    assert "subject square footage" in subject_missing.reason


def test_rent_comp_summary_audits_each_comp_instead_of_hiding_exclusions():
    from app.services.rent_comps import summarize_rent_comps

    summary = summarize_rent_comps(
        _listing(),
        [
            _comp(id=1),
            _comp(id=2, bedrooms=4),
            _comp(id=3, square_feet=2100),
            _comp(id=4, observed_on=date(2026, 1, 1)),
        ],
        as_of=date(2026, 8, 2),
    )
    audits = {assessment.comparable_id: assessment for assessment in summary.assessments}

    assert audits[1].eligible
    assert not audits[2].eligible
    assert audits[2].reasons == ("Bedroom count differs from subject",)
    assert not audits[3].eligible
    assert audits[3].square_feet_variance_pct == Decimal("40.0")
    assert "Square footage differs by more than 25%" in audits[3].reasons
    assert not audits[4].fresh
    assert audits[4].reasons == ("Observed 213 days ago; limit is 180 days",)


def test_rent_comp_summary_keeps_observed_and_explicitly_adjusted_rents_separate():
    from app.services.rent_comps import summarize_rent_comps

    summary = summarize_rent_comps(
        _listing(),
        [
            _comp(id=1, monthly_rent=Decimal("4000")),
            _comp(
                id=2,
                monthly_rent=Decimal("4200"),
                monthly_adjustment=Decimal("100"),
                adjustment_notes="Verified garage parking at the subject.",
            ),
            _comp(
                id=3,
                monthly_rent=Decimal("4400"),
                monthly_adjustment=Decimal("-100"),
                adjustment_notes="Comp has a renovated kitchen the subject lacks.",
            ),
        ],
        as_of=date(2026, 8, 2),
    )

    assert summary.median_monthly_rent == Decimal("4200.00")
    assert summary.median_adjusted_monthly_rent == Decimal("4300.00")
    assert summary.suggested_monthly_rent == Decimal("4300.00")
    assert summary.adjusted_count == 2
    assert summary.low_adjusted_monthly_rent == Decimal("4000.00")
    assert summary.high_adjusted_monthly_rent == Decimal("4300.00")


def test_rent_comp_evidence_quality_is_explainable_and_not_a_rent_forecast():
    from app.services.rent_comps import EVIDENCE_QUALITY_VERSION, RENT_COMP_MATCHING_VERSION, summarize_rent_comps

    limited = summarize_rent_comps(
        _listing(),
        [_comp(id=index, observed_on=date(2026, 8, 1)) for index in range(1, 4)],
        as_of=date(2026, 8, 2),
    )
    assert limited.suggested_monthly_rent == Decimal("4200.00")
    assert limited.evidence_quality_score == 69
    assert limited.evidence_quality_label == "Limited"
    assert limited.source_url_count == 0
    assert limited.distinct_source_count == 1
    assert limited.median_observation_age_days == 1

    strong = summarize_rent_comps(
        _listing(),
        [
            _comp(
                id=index,
                address_label=f"{index} Traceable Comp",
                source_label="MLS export" if index % 2 else "Broker tour",
                source_url=f"https://example.com/comps/{index}",
                observed_on=date(2026, 8, 1),
            )
            for index in range(1, 6)
        ],
        as_of=date(2026, 8, 2),
    )
    assert strong.evidence_quality_score == 100
    assert strong.evidence_quality_label == "Strong"
    assert strong.source_url_count == 5
    assert strong.distinct_source_count == 2
    assert EVIDENCE_QUALITY_VERSION == "rent-comp-evidence-v1"
    assert RENT_COMP_MATCHING_VERSION == "rent-comp-matching-v1"


def test_rental_comparables_are_private_and_supported_estimate_can_be_applied():
    from app import create_app
    from app.extensions import db
    from app.models import Listing, RentalComparable, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="agent@example.com", display_name="Agent")
        other = User(email="other-agent@example.com", display_name="Other")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = _listing(user_id=agent.id)
        db.session.add(listing)
        db.session.flush()
        for offset, rent in enumerate((4000, 4200, 4400), start=1):
            db.session.add(
                _comp(
                    user_id=agent.id,
                    listing_id=listing.id,
                    address_label=f"{offset} Comp Ave",
                    monthly_rent=Decimal(rent),
                    observed_on=date.today() - timedelta(days=offset),
                )
            )
        db.session.commit()

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        detail = client.get(f"/listings/{listing.id}")
        assert detail.status_code == 200
        assert b"RENTAL COMPARABLES" in detail.data
        assert b"Apply $4,200/mo" in detail.data
        report_page = client.get(f"/listings/{listing.id}/report")
        assert report_page.status_code == 200
        assert b"PROPERTY DECISION REPORT" in report_page.data
        assert b"Private agent workspace" in report_page.data
        assert b"$4,200/mo" in report_page.data

        response = client.post(f"/listings/{listing.id}/rent-comps/apply-estimate")
        assert response.status_code == 302
        assert db.session.get(Listing, listing.id).estimated_monthly_rent == Decimal("4200.00")

        comparable = db.session.scalar(db.select(RentalComparable).where(RentalComparable.listing_id == listing.id))
        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(other)
            from app.blueprints.listings.routes import adjust_rent_comp, delete_rent_comp, report

            with pytest.raises(NotFound):
                delete_rent_comp(listing.id, comparable.id)
            with pytest.raises(NotFound):
                adjust_rent_comp(listing.id, comparable.id)
            with pytest.raises(NotFound):
                report(listing.id)
        db.drop_all()


def test_rent_comp_adjustments_require_a_rationale_preserve_raw_rent_and_are_snapshotted():
    from app import create_app
    from app.extensions import db
    from app.models import ListingDecisionStatus, RentalComparable, User
    from app.services.decision_records import create_decision
    from app.services.rent_comps import summarize_rent_comps

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="adjustment-agent@example.com")
        db.session.add(agent)
        db.session.flush()
        listing = _listing(user_id=agent.id)
        db.session.add(listing)
        db.session.flush()
        for index, rent in enumerate((4000, 4200, 4400), start=1):
            db.session.add(
                _comp(
                    user_id=agent.id,
                    listing_id=listing.id,
                    address_label=f"{index} Adjustment Comp",
                    monthly_rent=Decimal(rent),
                    observed_on=date.today() - timedelta(days=index),
                )
            )
        db.session.commit()
        comparable = db.session.scalar(
            db.select(RentalComparable).where(RentalComparable.listing_id == listing.id).order_by(RentalComparable.id)
        )

        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        missing_reason = client.post(
            f"/listings/{listing.id}/rent-comps/{comparable.id}/adjust",
            data={"monthly_adjustment": "150", "adjustment_notes": ""},
        )
        assert missing_reason.status_code == 200
        assert b"Explain every non-zero manual adjustment." in missing_reason.data
        assert comparable.monthly_adjustment in (None, Decimal("0"))

        saved = client.post(
            f"/listings/{listing.id}/rent-comps/{comparable.id}/adjust",
            data={"monthly_adjustment": "150", "adjustment_notes": "Subject has verified off-street parking."},
        )
        assert saved.status_code == 302
        db.session.refresh(comparable)
        assert comparable.monthly_rent == Decimal("4000")
        assert comparable.monthly_adjustment == Decimal("150")
        assert comparable.adjusted_monthly_rent == Decimal("4150")
        assert summarize_rent_comps(listing).suggested_monthly_rent == Decimal("4200.00")

        decision = create_decision(
            user=agent,
            listing=listing,
            status=ListingDecisionStatus.PURSUING,
            notes="Snapshot adjusted comparable evidence.",
            buy_box=None,
        )
        db.session.add(decision)
        db.session.commit()
        snapshot_comp = decision.underwriting_snapshot["rental_comparables"]["records"][0]
        assert snapshot_comp["observed_monthly_rent"] == 4000.0
        assert snapshot_comp["monthly_adjustment"] == 150.0
        assert snapshot_comp["adjusted_monthly_rent"] == 4150.0
        assert snapshot_comp["adjustment_notes"] == "Subject has verified off-street parking."
        assert snapshot_comp["eligibility"] == {
            "eligible": True,
            "fresh": True,
            "reasons": [],
            "square_feet_variance_pct": 3.3,
            "bathroom_difference": 0.0,
        }
        snapshot_rent_evidence = decision.underwriting_snapshot["rental_comparables"]
        assert snapshot_rent_evidence["evidence_quality_version"] == "rent-comp-evidence-v1"
        assert snapshot_rent_evidence["matching_version"] == "rent-comp-matching-v1"
        assert snapshot_rent_evidence["evidence_quality_score"] == 66
        assert snapshot_rent_evidence["source_url_count"] == 0

        comparable.monthly_adjustment = Decimal("500")
        comparable.adjustment_notes = "Later live edit."
        db.session.commit()
        immutable_report = client.get(f"/listings/{listing.id}/decisions/{decision.id}/report")
        assert immutable_report.status_code == 200
        assert b"Eligibility at capture" in immutable_report.data
        assert b"Counted" in immutable_report.data
        assert b"Subject has verified off-street parking." in immutable_report.data
        assert b"Later live edit." not in immutable_report.data
        db.drop_all()


def test_rent_comp_form_rejects_unsafe_source_urls():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="url-agent@example.com")
        db.session.add(agent)
        db.session.commit()
        listing = _listing(user_id=agent.id)
        db.session.add(listing)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        response = client.post(
            f"/listings/{listing.id}/rent-comps/new",
            data={
                "address_label": "Unsafe Source Comp",
                "city": "San Diego",
                "state": "CA",
                "property_type": "Single Family",
                "bedrooms": "3",
                "square_feet": "1500",
                "monthly_rent": "4200",
                "observed_on": "2026-08-01",
                "source_label": "Manual",
                "source_url": "javascript:alert(1)",
            },
        )
        assert response.status_code == 200
        assert b"complete http:// or https://" in response.data
        db.drop_all()


def test_rent_comp_csv_parse_requires_a_complete_safe_schema_and_detects_duplicates():
    from app.services.rent_comp_import import parse_rental_comp_csv

    valid = b"""address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,observed_on,source_url\n1 Comp Ave,San Diego,ca,Single Family,3,1500,4200,08/01/2026,https://example.com/comp\n2 Comp Ave,San Diego,CA,Single Family,3,1550,4400,2026-08-02,\n"""
    result = parse_rental_comp_csv(
        io.BytesIO(valid), default_source_label="MLS export", max_rows=10
    )
    assert result.valid
    assert len(result.rows) == 2
    assert result.rows[0].values["state"] == "CA"
    assert result.rows[0].values["source_label"] == "MLS export"

    malformed = b"""address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,observed_on\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4200,2026-08-01\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4200,2026-08-01\n"""
    duplicate_result = parse_rental_comp_csv(
        io.BytesIO(malformed), default_source_label="MLS export", max_rows=10
    )
    assert not duplicate_result.valid
    assert "duplicate" in duplicate_result.errors[0]

    unsafe_result = parse_rental_comp_csv(
        io.BytesIO(
            b"address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,observed_on,source_url\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4200,2026-08-01,javascript:alert(1)\n"
        ),
        default_source_label="MLS export",
    )
    assert not unsafe_result.valid
    assert "source_url" in unsafe_result.errors[0]

    adjusted = parse_rental_comp_csv(
        io.BytesIO(
            b"address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,monthly_adjustment,adjustment_notes,observed_on\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4200,125,Subject has a verified garage,2026-08-01\n"
        ),
        default_source_label="MLS export",
    )
    assert adjusted.valid
    assert adjusted.rows[0].values["monthly_adjustment"] == Decimal("125")

    unsupported_adjustment = parse_rental_comp_csv(
        io.BytesIO(
            b"address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,monthly_adjustment,observed_on\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4200,125,2026-08-01\n"
        ),
        default_source_label="MLS export",
    )
    assert not unsupported_adjustment.valid
    assert "adjustment_notes" in unsupported_adjustment.errors[0]


def test_rent_comp_csv_import_is_private_atomic_and_idempotent():
    from app import create_app
    from app.extensions import db
    from app.models import RentalComparable, User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="csv-agent@example.com")
        other = User(email="csv-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = _listing(user_id=agent.id)
        db.session.add(listing)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True
        csv_data = b"""address_label,city,state,property_type,bedrooms,square_feet,monthly_rent,observed_on\n1 Comp Ave,San Diego,CA,Single Family,3,1500,4000,2026-08-01\n2 Comp Ave,San Diego,CA,Single Family,3,1550,4200,2026-08-01\n"""
        response = client.post(
            f"/listings/{listing.id}/rent-comps/import",
            data={
                "default_source_label": "MLS export",
                "csv_file": (io.BytesIO(csv_data), "rental-comps.csv"),
            },
        )
        assert response.status_code == 302
        assert db.session.scalar(
            db.select(db.func.count()).select_from(RentalComparable).where(RentalComparable.listing_id == listing.id)
        ) == 2
        repeat = client.post(
            f"/listings/{listing.id}/rent-comps/import",
            data={
                "default_source_label": "MLS export",
                "csv_file": (io.BytesIO(csv_data), "rental-comps.csv"),
            },
        )
        assert repeat.status_code == 302
        assert db.session.scalar(
            db.select(db.func.count()).select_from(RentalComparable).where(RentalComparable.listing_id == listing.id)
        ) == 2

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(other)
            from app.blueprints.listings.routes import import_rent_comps

            with pytest.raises(NotFound):
                import_rent_comps(listing.id)
        db.drop_all()


def test_rent_comp_template_download_is_private_and_matches_the_import_schema():
    from app import create_app
    from app.extensions import db
    from app.models import User

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        agent = User(email="template-agent@example.com")
        other = User(email="template-other@example.com")
        db.session.add_all([agent, other])
        db.session.flush()
        listing = _listing(user_id=agent.id)
        db.session.add(listing)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(agent.id)
            session["_fresh"] = True

        import_page = client.get(f"/listings/{listing.id}/rent-comps/import")
        assert import_page.status_code == 200
        assert b"Download CSV template" in import_page.data
        template = client.get(f"/listings/{listing.id}/rent-comps/template.csv")
        assert template.status_code == 200
        assert template.mimetype == "text/csv"
        assert template.headers["Cache-Control"] == "no-store, private"
        assert b"monthly_adjustment,adjustment_notes" in template.data

        from flask_login import login_user
        from werkzeug.exceptions import NotFound

        with app.test_request_context():
            login_user(other)
            from app.blueprints.listings.routes import download_rent_comp_template

            with pytest.raises(NotFound):
                download_rent_comp_template(listing.id)
        db.drop_all()
