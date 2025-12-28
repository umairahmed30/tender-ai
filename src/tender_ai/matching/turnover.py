"""Turnover comparison for the best three of five preceding years."""

from decimal import Decimal, InvalidOperation


def best_three(history, year):
    """Return the three largest amounts with years, validating all five."""
    try:
        figures = [(Decimal(str(history[str(y)])), y) for y in range(year - 5, year)]
        if any(not amount.is_finite() or amount < 0 for amount, _ in figures):
            raise ValueError
    except (TypeError, KeyError, ValueError, InvalidOperation) as exc:
        raise ValueError("Five valid annual amounts are required") from exc
    return sorted(figures, reverse=True)[:3]
