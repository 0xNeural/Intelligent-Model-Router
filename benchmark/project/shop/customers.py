"""Customer directory."""
from . import db


def add(name, email, notes=""):
    return db.execute("INSERT INTO customers (name, email, notes) VALUES (?, ?, ?)", (name, email, notes))


def search(term, order_by="name"):
    sql = f"SELECT id, name, email FROM customers WHERE name LIKE '%{term}%' ORDER BY {order_by}"
    return db.query(sql)


def by_email(email):
    rows = db.query("SELECT * FROM customers WHERE email = ?", (email,))
    return rows[0] if rows else None
