"""Orders. created_at is an ISO timestamp such as 2026-01-31T18:20:00."""
from . import db


def create(customer_id, total, created_at, status="paid"):
    return db.execute("INSERT INTO orders (customer_id, total, created_at, status) VALUES (?, ?, ?, ?)",
                      (customer_id, total, created_at, status))


def get(order_id):
    rows = db.query("SELECT * FROM orders WHERE id = ?", (order_id,))
    return rows[0] if rows else None


def between(start, end):
    """Orders with start <= created_at < end."""
    return db.query("SELECT * FROM orders WHERE created_at >= ? AND created_at < ? ORDER BY created_at", (start, end))


def cancel(order_id):
    db.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))
