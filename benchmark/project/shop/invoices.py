"""Monthly invoices."""
from .dates import iso, month_bounds


def period_label(year, month):
    start, end = month_bounds(year, month)
    return f"{iso(start)} / {iso(end)}"


def due_date(year, month):
    """Invoices are due on the last day of the month."""
    return iso(month_bounds(year, month)[1])
