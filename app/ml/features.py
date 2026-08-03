"""Builds the leak-free feature matrix behind the investment-appreciation model.

Every feature for a (region, as_of_date=T) row is computed from data timestamped <= T only.
The label uses data at T+12 months, so it's only defined for historical rows -- the trailing
12 months of "live" rows (where T+12 hasn't happened yet) get label=NaN by design. Those are
exactly the rows app/services/scoring.py scores with the trained model; train.py must drop
them before fitting (see split_labeled_rows).

Feature set, all computed purely from Zillow's own ZHVI series where FRED/Census aren't
available yet, so this works before the user has added API keys and expands automatically
once they do:
  * trailing 3/6/12/24-month appreciation and 12-month volatility
  * momentum (recent 3mo trend vs. the prior 3mo trend)
  * region ZHVI / national ZHVI ratio (normalizes across regions of very different price levels)
  * state unemployment rate + its 12-month change, inherited by every region in that state
    (county/metro regions don't have their own FRED series -- see the plan doc)
  * national mortgage rate, unemployment, inflation and policy-rate context, released with
    a conservative publication lag so the forecast never sees future macro observations
  * public supply, local labor, independent price-index, HUD rent, mortgage-flow, and FEMA
    risk context, each joined only after a source-specific conservative publication lag
  * Census ACS indicators (population, median household income, median gross rent), joined
    with an explicit publish-lag offset so a training row at T never sees an ACS estimate
    before it was actually public
"""

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.extensions import db
from app.models import FactorSource, MarketFactor, Region, RegionLevel
from app.services.data_sources.reference.us_states import FIPS_BY_ABBR

TRAILING_WINDOWS_MONTHS = (3, 6, 12, 24)
LABEL_HORIZON_MONTHS = 12
CENSUS_PUBLISH_LAG_DAYS = 365
FRED_PUBLISH_LAG_DAYS = 45
PUBLIC_SOURCE_PUBLISH_LAG_DAYS = {
    "BPS_PERMITS_TOTAL": 45,
    "BPS_PERMITS_SINGLE_FAMILY": 45,
    "BPS_PERMITS_MULTIFAMILY": 45,
    "BLS_UNEMPLOYMENT_RATE": 45,
    "BLS_EMPLOYMENT": 45,
    "BLS_LABOR_FORCE": 45,
    "FHFA_HPI": 60,
    "HUD_FMR_2BR": 365,
    "HMDA_APPLICATIONS": 365,
    "HMDA_ORIGINATIONS": 365,
    "HMDA_DENIAL_RATE": 365,
    "FEMA_RISK_SCORE": 365,
}

STATE_UNEMPLOYMENT_CODES = {abbr + "UR" for abbr in FIPS_BY_ABBR}

FEATURE_COLUMNS = [
    "trailing_3mo_appreciation",
    "trailing_6mo_appreciation",
    "trailing_12mo_appreciation",
    "trailing_24mo_appreciation",
    "volatility_12mo",
    "momentum_3mo",
    "zhvi_to_national_ratio",
    "state_unemployment_rate",
    "state_unemployment_change_12mo",
    "national_mortgage_rate",
    "national_unemployment_rate",
    "national_inflation_12mo",
    "national_fed_funds_rate",
    "bps_permits_total",
    "bps_permits_single_family",
    "bps_permits_multifamily",
    "bls_unemployment_rate",
    "bls_employment",
    "bls_labor_force",
    "fhfa_hpi",
    "hud_fmr_2br",
    "hmda_applications",
    "hmda_originations",
    "hmda_denial_rate",
    "fema_risk_score",
    "census_population",
    "census_median_household_income",
    "census_median_gross_rent",
]

LABEL_COLUMN = "label_appreciation_12mo"


def build_feature_frame(region_ids: list[int] | None = None) -> pd.DataFrame:
    """Returns one row per (region_id, as_of_date) with every column in FEATURE_COLUMNS plus
    LABEL_COLUMN (NaN for rows too recent to have a forward-12mo outcome yet)."""
    zhvi = _load_zhvi_frame(region_ids)
    regions = _load_region_frame()

    zhvi = zhvi.merge(regions, on="region_id", how="left")

    national = zhvi[zhvi["region_level"] == RegionLevel.COUNTRY.value][
        ["as_of_date", "value"]
    ].rename(columns={"value": "national_zhvi"})

    features = pd.concat(
        (
            _region_trailing_features(region_id, group)
            for region_id, group in zhvi.groupby("region_id", sort=False)
        ),
        ignore_index=True,
    )
    features = features.merge(regions, on="region_id", how="left")
    features = features.merge(national, on="as_of_date", how="left")
    features["zhvi_to_national_ratio"] = features["value"] / features["national_zhvi"]

    features = _attach_state_unemployment(features)
    features = _attach_national_macro(features)
    features = _attach_public_market_context(features)
    features = _attach_census(features)

    return features


def split_labeled_rows(features: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Splits into (rows with a known label, rows too recent to have one -- i.e. live-scoring rows)."""
    labeled = features[features[LABEL_COLUMN].notna()].copy()
    unlabeled = features[features[LABEL_COLUMN].isna()].copy()
    return labeled, unlabeled


def _load_zhvi_frame(region_ids: list[int] | None = None) -> pd.DataFrame:
    # ZIP history is intentionally excluded from the training matrix. It adds millions of
    # near-duplicate rows and makes a local refresh memory-bound; ZIPs still receive the
    # transparent area scorecard, while the predictive model trains on stable national/state/
    # metro/county series and remains practical to rerun on a laptop.
    model_levels = [
        RegionLevel.COUNTRY,
        RegionLevel.STATE,
        RegionLevel.METRO,
        RegionLevel.COUNTY,
    ]
    query = (
        select(MarketFactor.region_id, MarketFactor.as_of_date, MarketFactor.value)
        .join(Region, Region.id == MarketFactor.region_id)
        .where(MarketFactor.source == FactorSource.ZILLOW, MarketFactor.series_code == "ZHVI")
    )
    if region_ids:
        # A single ZIP forecast needs only that ZIP and the national normalization series.
        query = query.where(
            (MarketFactor.region_id.in_(region_ids))
            | (Region.region_level == RegionLevel.COUNTRY)
        )
    else:
        query = query.where(Region.region_level.in_(model_levels))
    rows = db.session.execute(query).all()
    df = pd.DataFrame(rows, columns=["region_id", "as_of_date", "value"])
    df["as_of_date"] = pd.to_datetime(df["as_of_date"])
    return df


def _load_region_frame() -> pd.DataFrame:
    rows = db.session.execute(
        select(Region.id, Region.region_level, Region.state_abbr, Region.fips)
    ).all()
    df = pd.DataFrame(rows, columns=["region_id", "region_level", "state_abbr", "fips"])
    df["region_level"] = df["region_level"].apply(
        lambda lvl: lvl.value if lvl is not None else None
    )
    return df


def _region_trailing_features(region_id: int, group: pd.DataFrame) -> pd.DataFrame:
    g = group.sort_values("as_of_date").reset_index(drop=True)
    out = pd.DataFrame(
        {"region_id": region_id, "as_of_date": g["as_of_date"], "value": g["value"]}
    )

    for months in TRAILING_WINDOWS_MONTHS:
        out[f"trailing_{months}mo_appreciation"] = (
            g["value"] / g["value"].shift(months) - 1
        )

    out["volatility_12mo"] = g["value"].pct_change().rolling(12).std()

    prior_3mo = g["value"].shift(3) / g["value"].shift(6) - 1
    out["momentum_3mo"] = out["trailing_3mo_appreciation"] - prior_3mo

    out[LABEL_COLUMN] = g["value"].shift(-LABEL_HORIZON_MONTHS) / g["value"] - 1
    return out


def _attach_state_unemployment(features: pd.DataFrame) -> pd.DataFrame:
    rows = db.session.execute(
        select(
            MarketFactor.region_id, MarketFactor.as_of_date, MarketFactor.value
        ).where(
            MarketFactor.source == FactorSource.FRED,
            MarketFactor.series_code.in_(STATE_UNEMPLOYMENT_CODES),
        )
    ).all()

    features = features.sort_values("as_of_date")
    if not rows:
        features["state_unemployment_rate"] = np.nan
        features["state_unemployment_change_12mo"] = np.nan
        return features

    unemployment = pd.DataFrame(
        rows, columns=["region_id", "as_of_date", "state_unemployment_rate"]
    )
    unemployment["as_of_date"] = pd.to_datetime(unemployment["as_of_date"])

    # These rows are keyed by the *state* Region's own id (fred.py attaches them there), so
    # bring in state_abbr to re-key onto every region (state/metro/county) sharing that state.
    state_regions = db.session.execute(
        select(Region.id, Region.state_abbr).where(
            Region.region_level == RegionLevel.STATE
        )
    ).all()
    state_abbr_by_id = dict(state_regions)
    unemployment["state_abbr"] = unemployment["region_id"].map(state_abbr_by_id)
    unemployment = unemployment.dropna(subset=["state_abbr"]).sort_values("as_of_date")
    unemployment["state_unemployment_change_12mo"] = unemployment.groupby("state_abbr")[
        "state_unemployment_rate"
    ].diff(12)

    return pd.merge_asof(
        features,
        unemployment[
            [
                "as_of_date",
                "state_abbr",
                "state_unemployment_rate",
                "state_unemployment_change_12mo",
            ]
        ],
        on="as_of_date",
        by="state_abbr",
        direction="backward",
    )


def _attach_national_macro(features: pd.DataFrame) -> pd.DataFrame:
    """Join country-level FRED context using a conservative observation publication lag."""
    columns = [
        "national_mortgage_rate",
        "national_unemployment_rate",
        "national_inflation_12mo",
        "national_fed_funds_rate",
    ]
    rows = db.session.execute(
        select(
            MarketFactor.series_code,
            MarketFactor.as_of_date,
            MarketFactor.value,
        )
        .join(Region, Region.id == MarketFactor.region_id)
        .where(
            MarketFactor.source == FactorSource.FRED,
            Region.region_level == RegionLevel.COUNTRY,
            MarketFactor.series_code.in_({"MORTGAGE30US", "UNRATE", "CPIAUCSL", "FEDFUNDS"}),
        )
    ).all()
    features = features.sort_values("as_of_date")
    if not rows:
        for column in columns:
            features[column] = np.nan
        return features

    macro = pd.DataFrame(rows, columns=["series_code", "as_of_date", "value"])
    macro["as_of_date"] = pd.to_datetime(macro["as_of_date"])
    cpi = macro[macro["series_code"] == "CPIAUCSL"].sort_values("as_of_date").copy()
    cpi["national_inflation_12mo"] = cpi["value"].pct_change(12)
    macro = macro.pivot_table(
        index="as_of_date", columns="series_code", values="value", aggfunc="last"
    ).reset_index()
    macro = macro.merge(
        cpi[["as_of_date", "national_inflation_12mo"]], on="as_of_date", how="left"
    ).rename(
        columns={
            "MORTGAGE30US": "national_mortgage_rate",
            "UNRATE": "national_unemployment_rate",
            "FEDFUNDS": "national_fed_funds_rate",
        }
    )
    for column in columns:
        if column not in macro:
            macro[column] = np.nan
    # The stored period date is not necessarily when FRED made an observation public.
    # A fixed 45-day delay is deliberately conservative and avoids future-information leakage.
    macro["as_of_date"] = macro["as_of_date"] + pd.Timedelta(days=FRED_PUBLISH_LAG_DAYS)
    return pd.merge_asof(
        features,
        macro[["as_of_date"] + columns].sort_values("as_of_date"),
        on="as_of_date",
        direction="backward",
    )


def _attach_public_market_context(features: pd.DataFrame) -> pd.DataFrame:
    """Attach optional professional public data after source-specific publication lags."""
    columns = [
        "bps_permits_total",
        "bps_permits_single_family",
        "bps_permits_multifamily",
        "bls_unemployment_rate",
        "bls_employment",
        "bls_labor_force",
        "fhfa_hpi",
        "hud_fmr_2br",
        "hmda_applications",
        "hmda_originations",
        "hmda_denial_rate",
        "fema_risk_score",
    ]
    code_to_column = {
        "BPS_PERMITS_TOTAL": "bps_permits_total",
        "BPS_PERMITS_SINGLE_FAMILY": "bps_permits_single_family",
        "BPS_PERMITS_MULTIFAMILY": "bps_permits_multifamily",
        "BLS_UNEMPLOYMENT_RATE": "bls_unemployment_rate",
        "BLS_EMPLOYMENT": "bls_employment",
        "BLS_LABOR_FORCE": "bls_labor_force",
        "FHFA_HPI": "fhfa_hpi",
        "HUD_FMR_2BR": "hud_fmr_2br",
        "HMDA_APPLICATIONS": "hmda_applications",
        "HMDA_ORIGINATIONS": "hmda_originations",
        "HMDA_DENIAL_RATE": "hmda_denial_rate",
        "FEMA_RISK_SCORE": "fema_risk_score",
    }
    rows = db.session.execute(
        select(
            MarketFactor.region_id,
            MarketFactor.series_code,
            MarketFactor.as_of_date,
            MarketFactor.value,
        ).where(MarketFactor.series_code.in_(code_to_column))
    ).all()
    if not rows:
        for column in columns:
            features[column] = np.nan
        return features
    context = pd.DataFrame(rows, columns=["region_id", "series_code", "as_of_date", "value"])
    context["as_of_date"] = pd.to_datetime(context["as_of_date"])
    context["available_date"] = context.apply(
        lambda row: row["as_of_date"]
        + pd.Timedelta(days=PUBLIC_SOURCE_PUBLISH_LAG_DAYS[row["series_code"]]),
        axis=1,
    )
    context["column"] = context["series_code"].map(code_to_column)
    wide = context.pivot_table(
        index=["region_id", "available_date"], columns="column", values="value", aggfunc="last"
    ).reset_index()
    for column in columns:
        if column not in wide:
            wide[column] = np.nan
    left = features.sort_values(["as_of_date", "region_id"])
    right = wide.rename(columns={"available_date": "as_of_date"}).sort_values(
        ["as_of_date", "region_id"]
    )
    return pd.merge_asof(
        left,
        right[["as_of_date", "region_id"] + columns],
        on="as_of_date",
        by="region_id",
        direction="backward",
    )


def _attach_census(features: pd.DataFrame) -> pd.DataFrame:
    rows = db.session.execute(
        select(
            MarketFactor.region_id,
            MarketFactor.series_code,
            MarketFactor.as_of_date,
            MarketFactor.value,
        ).where(MarketFactor.source == FactorSource.CENSUS)
    ).all()

    features = features.sort_values("as_of_date")
    census_columns = {
        "POPULATION": "census_population",
        "MEDIAN_HOUSEHOLD_INCOME": "census_median_household_income",
        "MEDIAN_GROSS_RENT": "census_median_gross_rent",
    }
    if not rows:
        for col in census_columns.values():
            features[col] = np.nan
        return features

    census = pd.DataFrame(
        rows, columns=["region_id", "series_code", "as_of_date", "value"]
    )
    census["as_of_date"] = pd.to_datetime(census["as_of_date"])
    # Publish-lag offset: an ACS estimate labeled for year Y isn't actually public until
    # roughly a year later. Shifting the join date forward means merge_asof only matches a
    # training row at T against Census data that would genuinely have been available by T.
    census["publish_date"] = census["as_of_date"] + pd.Timedelta(
        days=CENSUS_PUBLISH_LAG_DAYS
    )

    wide = census.pivot_table(
        index=["region_id", "publish_date"], columns="series_code", values="value"
    ).reset_index()
    wide = wide.rename(
        columns={
            code: col for code, col in census_columns.items() if code in wide.columns
        }
    )
    for col in census_columns.values():
        if col not in wide.columns:
            wide[col] = np.nan
    wide = wide.sort_values("publish_date").rename(
        columns={"publish_date": "as_of_date"}
    )
    # Convert all datatypes to datetime64[s], was causing issues with mismatch in dtypes
    features["as_of_date"] = pd.to_datetime(features["as_of_date"]).astype(
        "datetime64[s]"
    )
    wide["as_of_date"] = pd.to_datetime(wide["as_of_date"]).astype("datetime64[s]")

    return pd.merge_asof(
        features,
        wide[["as_of_date", "region_id"] + list(census_columns.values())],
        on="as_of_date",
        by="region_id",
        direction="backward",
    )
