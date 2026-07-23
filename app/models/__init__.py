"""All models are imported here so Alembic's autogenerate can discover them via `db.metadata`."""

from app.models.investment_score import InvestmentLabel, InvestmentScore
from app.models.lender import Lender, LoanScenario
from app.models.listing import Listing
from app.models.market_factor import FactorSource, MarketFactor
from app.models.region import Region, RegionLevel

__all__ = [
    "Region",
    "RegionLevel",
    "MarketFactor",
    "FactorSource",
    "Listing",
    "Lender",
    "LoanScenario",
    "InvestmentScore",
    "InvestmentLabel",
]
