"""Shopping cart."""


class Cart:
    def __init__(self):
        self.items = []

    def add(self, sku, price, qty=1):
        if qty < 1:
            raise ValueError("qty must be positive")
        self.items.append({"sku": sku, "price": price, "qty": qty})

    def subtotal(self):
        return round(sum(i["price"] * i["qty"] for i in self.items), 2)

    def count(self):
        return sum(i["qty"] for i in self.items)
