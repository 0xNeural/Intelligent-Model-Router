"""Sales reports."""
from . import orders
from .dates import iso, month_bounds


def monthly_total(year, month):
    start, end = month_bounds(year, month)
    rows = orders.between(iso(start), iso(end))
    return round(sum(r["total"] for r in rows if r["status"] == "paid"), 2)


def yearly_totals(year):
    return {m: monthly_total(year, m) for m in range(1, 13)}


def best_month(year):
    totals = yearly_totals(year)
    return max(totals, key=totals.get)
