import unittest
from shop import customers, db, emails, inventory, invoices, orders, reports
from shop.cart import Cart


class Shop(unittest.TestCase):
    def setUp(self):
        db.reset()

    def test_cart(self):
        c = Cart()
        c.add("a", 10, 2)
        self.assertEqual(c.subtotal(), 20)

    def test_report(self):
        orders.create(1, 50, "2026-01-10T10:00:00")
        self.assertEqual(reports.monthly_total(2026, 1), 50)

    def test_invoice(self):
        self.assertEqual(invoices.period_label(2026, 1), "2026-01-01 / 2026-01-31")

    def test_customers(self):
        customers.add("Anna", "a@x.it")
        self.assertEqual(customers.search("nn")[0]["name"], "Anna")

    def test_inventory(self):
        inventory.set_stock("s", 2)
        self.assertTrue(inventory.reserve(1, "s", 2))
        self.assertFalse(inventory.reserve(2, "s", 1))

    def test_emails(self):
        self.assertIn("1.234,50 €", emails.order_confirmation("Al", 1, 1234.5))
