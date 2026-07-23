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
    "census_population",
    "census_median_household_income",
    "census_median_gross_rent",
]

LABEL_COLUMN = "label_appreciation_12mo"


def build_feature_frame() -> pd.DataFrame:
    """Returns one row per (region_id, as_of_date) with every column in FEATURE_COLUMNS plus
    LABEL_COLUMN (NaN for rows too recent to have a forward-12mo outcome yet)."""
    zhvi = _load_zhvi_frame()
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
    features = _attach_census(features)

    return features


def split_labeled_rows(features: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Splits into (rows with a known label, rows too recent to have one -- i.e. live-scoring rows)."""
    labeled = features[features[LABEL_COLUMN].notna()].copy()
    unlabeled = features[features[LABEL_COLUMN].isna()].copy()
    return labeled, unlabeled


def _load_zhvi_frame() -> pd.DataFrame:
    rows = db.session.execute(
        select(
            MarketFactor.region_id, MarketFactor.as_of_date, MarketFactor.value
        ).where(
            MarketFactor.source == FactorSource.ZILLOW,
            MarketFactor.series_code == "ZHVI",
        )
    ).all()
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
