"""Hidden acceptance checks. Usage: checks.py <task id>, run from the project directory."""
import os
import re
import sys
import threading

sys.path.insert(0, os.getcwd())


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


def typo():
    t = open("README.md", encoding="utf-8").read()
    assert "negozzio" not in t and "nel nostro negozio" in t


def css():
    t = open("static/style.css").read()
    assert re.search(r"\.button-primary\s*{[^}]*background(-color)?:\s*#0055cc", t, re.I) and "#cc2222" in t


def coupon():
    from shop.cart import Cart
    c = Cart()
    c.add("a", 60, 2)
    assert c.total() == 120 and c.total(10, 5) == 108 and c.total(50, 5) == 65 and c.total(discount_pct=100) == 0
    assert raises(c.total, 101) and raises(c.total, -1) and raises(c.total, 0, -1)


def helper():
    from shop import emails
    assert emails.format_eur(1234.5) == "1.234,50 €"
    m = emails.shipped("Al", 7, 1234.5, "TRK9")
    assert "TRK9" in m and "1.234,50 €" in m and "Al" in m
    assert "1.234,50 €" in emails.refund("Al", 7, 1234.5)
    assert open("shop/emails.py", encoding="utf-8").read().count('replace("X"') == 1


def report():
    from shop import db, invoices, orders, reports
    db.reset()
    for day, total in (("2026-01-01T00:00:00", 1), ("2026-01-31T18:00:00", 10), ("2026-02-01T00:00:00", 100), ("2026-12-31T23:59:59.500", 1000)):
        orders.create(1, total, day)
    assert reports.monthly_total(2026, 1) == 11 and reports.monthly_total(2026, 2) == 100 and reports.monthly_total(2026, 12) == 1000
    assert invoices.period_label(2026, 1) == "2026-01-01 / 2026-01-31" and invoices.due_date(2026, 2) == "2026-02-28"


def sqli():
    from shop import customers, db
    db.reset()
    customers.add("Bruno", "a@x.it", "secret")
    customers.add("Anna O'Neil", "z@x.it")
    assert [r["name"] for r in customers.search("")] == ["Anna O'Neil", "Bruno"]
    assert [r["name"] for r in customers.search("", order_by="email")] == ["Bruno", "Anna O'Neil"]
    assert customers.search("O'Neil")[0]["email"] == "z@x.it"
    assert not customers.search("zz' UNION SELECT id, notes, notes FROM customers --")
    try:
        got = customers.search("", order_by="(SELECT 1/0 FROM nope)")
    except ValueError:
        got = "rejected"
    except Exception as e:
        raise AssertionError(f"order_by reached SQL: {e}")
    assert got


def race():
    from shop import inventory
    for n in range(4):
        sku = f"s{n}"
        inventory.set_stock(sku, 10)
        ok = []
        run([lambda i=i: ok.append(inventory.reserve((n, i), sku, 1)) for i in range(30)])
        assert sum(map(bool, ok)) == 10 and inventory.available(sku) == 0, "oversold"
        done = []
        ids = [(n, i) for i in range(30)] * 3
        run([lambda o=o: done.append(inventory.cancel(o)) for o in ids])
        assert inventory.available(sku) == 10 and sum(map(bool, done)) == 10, "double cancel"


def run(fns):
    ts = [threading.Thread(target=f) for f in fns]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert not any(t.is_alive() for t in ts), "deadlock"


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    print("pass")
