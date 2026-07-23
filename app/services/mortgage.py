"""Pure mortgage math: no ORM/Flask imports, so every function here is independently testable.

Scope is deliberately limited to what a lender-comparison tool needs: monthly payment, total
interest, PMI, cash to close, and an effective-APR figure that folds points/fees into a
single comparable rate. Refinancing, ARMs, and payoff-acceleration schedules are out of
scope -- nothing in the app currently asks for them.
"""

from dataclasses import dataclass


def monthly_payment(principal: float, annual_rate_pct: float, term_years: int) -> float:
    """Standard fixed-rate amortization formula for the monthly principal & interest payment."""
    n_payments = term_years * 12
    monthly_rate = annual_rate_pct / 100 / 12
    if monthly_rate == 0:
        return principal / n_payments
    growth = (1 + monthly_rate) ** n_payments
    return principal * (monthly_rate * growth) / (growth - 1)


def total_interest(principal: float, annual_rate_pct: float, term_years: int) -> float:
    payment = monthly_payment(principal, annual_rate_pct, term_years)
    return payment * term_years * 12 - principal


def pmi_monthly(loan_amount: float, home_value: float, pmi_rate_pct: float) -> float:
    """Private mortgage insurance only applies once loan-to-value exceeds 80%.

    `pmi_rate_pct` is a user-supplied annual estimate (no external PMI-rate source is wired
    up), applied as a percentage of the loan balance and divided into a monthly figure.
    """
    if home_value <= 0:
        return 0.0
    loan_to_value = loan_amount / home_value
    if loan_to_value <= 0.80:
        return 0.0
    return loan_amount * (pmi_rate_pct / 100) / 12


def cash_to_close(down_payment: float, loan_amount: float, points: float, lender_fees: float) -> float:
    points_cost = loan_amount * (points / 100)
    return down_payment + points_cost + lender_fees


def effective_apr(
    loan_amount: float,
    annual_rate_pct: float,
    term_years: int,
    points: float = 0.0,
    lender_fees: float = 0.0,
) -> float:
    """The annualized rate that equates the loan's payment stream to what's actually financed
    net of upfront points/fees -- this is the real apples-to-apples number for comparing two
    lenders quoting different combinations of rate, points, and fees.

    Solved via bisection rather than a closed form (there isn't one) or `scipy` (not worth
    the dependency for a single root-find): payment(loan_amount, quoted_rate) is fixed by
    the quote, and we search for the monthly rate whose payment stream, discounted back,
    equals the amount the borrower actually nets after points/fees are paid out of the loan.
    """
    payment = monthly_payment(loan_amount, annual_rate_pct, term_years)
    net_proceeds = loan_amount - loan_amount * (points / 100) - lender_fees
    n_payments = term_years * 12

    def present_value(monthly_rate: float) -> float:
        if monthly_rate == 0:
            return payment * n_payments
        return payment * (1 - (1 + monthly_rate) ** -n_payments) / monthly_rate

    # present_value() is strictly decreasing in monthly_rate, and 0%..100%/mo comfortably
    # brackets any realistic mortgage quote, so plain bisection converges reliably here.
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if present_value(mid) > net_proceeds:
            lo = mid
        else:
            hi = mid

    monthly_rate = (lo + hi) / 2
    return monthly_rate * 12 * 100


@dataclass
class ScenarioSummary:
    loan_amount: float
    monthly_principal_and_interest: float
    monthly_pmi: float
    monthly_payment_total: float
    total_interest_paid: float
    cash_to_close_amount: float
    effective_apr_pct: float


def summarize_scenario(
    home_value: float,
    down_payment: float,
    annual_rate_pct: float,
    term_years: int,
    points: float = 0.0,
    lender_fees: float = 0.0,
    pmi_rate_pct: float = 0.0,
) -> ScenarioSummary:
    """Rolls up every figure a listing/scenario comparison page needs from one call."""
    loan_amount = home_value - down_payment
    p_and_i = monthly_payment(loan_amount, annual_rate_pct, term_years)
    pmi = pmi_monthly(loan_amount, home_value, pmi_rate_pct)

    return ScenarioSummary(
        loan_amount=loan_amount,
        monthly_principal_and_interest=p_and_i,
        monthly_pmi=pmi,
        monthly_payment_total=p_and_i + pmi,
        total_interest_paid=total_interest(loan_amount, annual_rate_pct, term_years),
        cash_to_close_amount=cash_to_close(down_payment, loan_amount, points, lender_fees),
        effective_apr_pct=effective_apr(loan_amount, annual_rate_pct, term_years, points, lender_fees),
    )
