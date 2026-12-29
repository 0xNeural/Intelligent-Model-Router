"""SQLite access. One connection per call keeps threads independent."""
import sqlite3
import threading

_local = threading.local()
PATH = "file:shop?mode=memory&cache=shared"
_keep = sqlite3.connect(PATH, uri=True, check_same_thread=False)

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (id INTEGER PRIMARY KEY, name TEXT, email TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, customer_id INTEGER, total REAL, created_at TEXT, status TEXT);
"""
_keep.executescript(SCHEMA)


def connect():
    if not hasattr(_local, "conn"):
        _local.conn = sqlite3.connect(PATH, uri=True)
        _local.conn.row_factory = sqlite3.Row
    return _local.conn


def query(sql, args=()):
    return [dict(r) for r in connect().execute(sql, args).fetchall()]


def execute(sql, args=()):
    conn = connect()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.lastrowid


def reset():
    execute("DELETE FROM customers")
    execute("DELETE FROM orders")
