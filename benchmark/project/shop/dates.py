"""Date helpers shared by reports and invoices."""
import calendar
from datetime import date


def month_bounds(year, month):
    """First and last day of the month."""
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def iso(day):
    return day.isoformat()


def quarter_of(day):
    return (day.month - 1) // 3 + 1
