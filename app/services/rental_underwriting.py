"""Conservative, deterministic rental-underwriting metrics from explicit user inputs."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.models import BuyBox, Listing
from app.services.mortgage import monthly_payment


@dataclass(frozen=True)
class RentalUnderwriting:
    gross_scheduled_rent_annual: float
    vacancy_loss_annual: float
    effective_gross_income_annual: float
    property_tax_annual: float
    insurance_annual: float
    hoa_annual: float
    property_management_annual: float
    utilities_annual: float
    repairs_and_maintenance_annual: float
    capital_reserve_annual: float
    turnover_reserve_annual: float
    operating_expenses_annual: float
    net_operating_income_annual: float
    cap_rate_pct: float
    annual_debt_service: float
    dscr: float | None
    annual_cash_flow: float
    monthly_cash_flow: float
    cash_invested: float
    cash_on_cash_return_pct: float | None


@dataclass(frozen=True)
class StressTestResult:
    name: str
    description: str
    rent_change_pct: float
    vacancy_rate_pct: float
    expense_change_pct: float
    interest_rate_pct: float
    underwriting: RentalUnderwriting


def underwrite(listing: Listing, buy_box: BuyBox) -> tuple[RentalUnderwriting | None, list[str]]:
    """Return a preliminary rental result only when every cost input has been entered.

    A user can enter explicit zero for an inapplicable expense. Missing values are returned as a
    list so callers never confuse unknown costs with a profitable property.
    """
    return underwrite_with_assumptions(
        listing,
        down_payment_pct=buy_box.down_payment_pct,
        interest_rate_pct=buy_box.interest_rate_pct,
        loan_term_years=buy_box.loan_term_years,
        vacancy_rate_pct=buy_box.vacancy_rate_pct,
    )


def underwrite_with_assumptions(
    listing: Listing,
    *,
    down_payment_pct: float,
    interest_rate_pct: float,
    loan_term_years: int,
    vacancy_rate_pct: float,
    rent_multiplier: float = 1.0,
    expense_multiplier: float = 1.0,
) -> tuple[RentalUnderwriting | None, list[str]]:
    """Calculate with stated assumptions; used for deterministic stress-test scenarios."""
    required = {
        "estimated monthly rent": listing.estimated_monthly_rent,
        "annual property tax": listing.annual_property_tax,
        "annual insurance": listing.annual_insurance,
        "monthly HOA": listing.monthly_hoa,
        "monthly property management": listing.monthly_property_management,
        "monthly owner-paid utilities": listing.monthly_utilities,
        "monthly repairs and maintenance": listing.monthly_maintenance,
        "monthly capital-expenditure reserve": listing.monthly_capital_reserve,
        "monthly turnover/leasing reserve": listing.monthly_turnover_reserve,
    }
    missing = [label for label, value in required.items() if value is None]
    if missing:
        return None, missing
    price = _number(listing.list_price)
    if price <= 0:
        return None, ["purchase price"]
    monthly_rent = _number(listing.estimated_monthly_rent) * rent_multiplier
    annual_rent = monthly_rent * 12
    vacancy_loss = annual_rent * vacancy_rate_pct / 100
    effective_income = annual_rent - vacancy_loss
    property_tax_annual = _number(listing.annual_property_tax) * expense_multiplier
    insurance_annual = _number(listing.annual_insurance) * expense_multiplier
    hoa_annual = _number(listing.monthly_hoa) * 12 * expense_multiplier
    property_management_annual = _number(listing.monthly_property_management) * 12 * expense_multiplier
    utilities_annual = _number(listing.monthly_utilities) * 12 * expense_multiplier
    repairs_and_maintenance_annual = _number(listing.monthly_maintenance) * 12 * expense_multiplier
    capital_reserve_annual = _number(listing.monthly_capital_reserve) * 12 * expense_multiplier
    turnover_reserve_annual = _number(listing.monthly_turnover_reserve) * 12 * expense_multiplier
    operating_expenses = sum(
        (
            property_tax_annual,
            insurance_annual,
            hoa_annual,
            property_management_annual,
            utilities_annual,
            repairs_and_maintenance_annual,
            capital_reserve_annual,
            turnover_reserve_annual,
        )
    )
    noi = effective_income - operating_expenses
    down_payment = price * down_payment_pct / 100
    loan_amount = price - down_payment
    annual_debt_service = monthly_payment(loan_amount, interest_rate_pct, loan_term_years) * 12
    annual_cash_flow = noi - annual_debt_service
    return (
        RentalUnderwriting(
            gross_scheduled_rent_annual=annual_rent,
            vacancy_loss_annual=vacancy_loss,
            effective_gross_income_annual=effective_income,
            property_tax_annual=property_tax_annual,
            insurance_annual=insurance_annual,
            hoa_annual=hoa_annual,
            property_management_annual=property_management_annual,
            utilities_annual=utilities_annual,
            repairs_and_maintenance_annual=repairs_and_maintenance_annual,
            capital_reserve_annual=capital_reserve_annual,
            turnover_reserve_annual=turnover_reserve_annual,
            operating_expenses_annual=operating_expenses,
            net_operating_income_annual=noi,
            cap_rate_pct=noi / price * 100,
            annual_debt_service=annual_debt_service,
            dscr=noi / annual_debt_service if annual_debt_service else None,
            annual_cash_flow=annual_cash_flow,
            monthly_cash_flow=annual_cash_flow / 12,
            cash_invested=down_payment,
            cash_on_cash_return_pct=annual_cash_flow / down_payment * 100 if down_payment else None,
        ),
        [],
    )


def stress_test(listing: Listing, buy_box: BuyBox) -> tuple[list[StressTestResult], list[str]]:
    """Apply documented downside cases to the same user-entered operating inputs.

    The scenarios are screening sensitivities, not forecasts: downside applies a 10% rent cut,
    five additional vacancy points, 10% higher operating costs, and a one-point rate increase;
    severe doubles each shock. These assumptions are stored with decision records.
    """
    scenarios = (
        ("Base", "Current buy-box underwriting assumptions.", 0.0, 0.0, 0.0, 0.0),
        ("Downside", "10% lower rent, +5 vacancy points, +10% costs, +1 rate point.", -10.0, 5.0, 10.0, 1.0),
        ("Severe", "20% lower rent, +10 vacancy points, +20% costs, +2 rate points.", -20.0, 10.0, 20.0, 2.0),
    )
    tests: list[StressTestResult] = []
    for name, description, rent_change, vacancy_delta, expense_change, rate_delta in scenarios:
        result, missing = underwrite_with_assumptions(
            listing,
            down_payment_pct=buy_box.down_payment_pct,
            interest_rate_pct=buy_box.interest_rate_pct + rate_delta,
            loan_term_years=buy_box.loan_term_years,
            vacancy_rate_pct=min(100, buy_box.vacancy_rate_pct + vacancy_delta),
            rent_multiplier=1 + rent_change / 100,
            expense_multiplier=1 + expense_change / 100,
        )
        if missing:
            return [], missing
        assert result is not None
        tests.append(
            StressTestResult(
                name=name,
                description=description,
                rent_change_pct=rent_change,
                vacancy_rate_pct=min(100, buy_box.vacancy_rate_pct + vacancy_delta),
                expense_change_pct=expense_change,
                interest_rate_pct=buy_box.interest_rate_pct + rate_delta,
                underwriting=result,
            )
        )
    return tests, []


def _number(value) -> float:
    return float(Decimal(value))
