"""All models are imported here so Alembic's autogenerate can discover them via `db.metadata`."""

from app.models.investment_score import InvestmentLabel, InvestmentScore
from app.models.backtest import (
    AppreciationBacktestResult,
    AppreciationBacktestRun,
    ListingForecast,
)
from app.models.lender import Lender, LoanScenario
from app.models.listing import Listing, ListingDecision, ListingDecisionStatus, RentalComparable
from app.models.listing_comparison import ListingComparisonRecord
from app.models.market_factor import FactorSource, MarketFactor
from app.models.data_intelligence import (
    CoverageStatus,
    DataSourceCoverage,
    ParcelRecord,
    ParcelSource,
    PropertyTransaction,
)
from app.models.region import Region, RegionLevel
from app.models.refresh_run import DataRefreshRun, RefreshStatus
from app.models.user import OAuthIdentity, User
from app.models.workspace import (
    AreaBrief,
    AreaRecommendation,
    AreaSnapshot,
    ActionItem,
    ActionItemPriority,
    ActionItemStatus,
    BuyBox,
    ClientMatter,
    ClientMatterStage,
    RentCompPolicy,
    SavedArea,
    SavedAreaStatus,
)

__all__ = [
    "Region",
    "RegionLevel",
    "MarketFactor",
    "FactorSource",
    "DataSourceCoverage",
    "CoverageStatus",
    "ParcelRecord",
    "ParcelSource",
    "PropertyTransaction",
    "Listing",
    "ListingDecision",
    "ListingDecisionStatus",
    "ListingComparisonRecord",
    "RentalComparable",
    "Lender",
    "LoanScenario",
    "InvestmentScore",
    "InvestmentLabel",
    "User",
    "OAuthIdentity",
    "SavedArea",
    "SavedAreaStatus",
    "ActionItem",
    "ActionItemPriority",
    "ActionItemStatus",
    "BuyBox",
    "ClientMatter",
    "ClientMatterStage",
    "RentCompPolicy",
    "AreaSnapshot",
    "AreaRecommendation",
    "AreaBrief",
    "DataRefreshRun",
    "RefreshStatus",
    "AppreciationBacktestRun",
    "AppreciationBacktestResult",
    "ListingForecast",
]
