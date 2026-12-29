"""Stock reservations, called by many request threads."""
import time

_stock = {}
_reservations = {}


def _read(sku):
    time.sleep(0.001)  # storage latency
    return _stock.get(sku, 0)


def _write(sku, qty):
    time.sleep(0.001)
    _stock[sku] = qty


def set_stock(sku, qty):
    _write(sku, qty)


def available(sku):
    return _read(sku)


def reserve(order_id, sku, qty):
    """Reserve qty pieces. Return False when there is not enough stock."""
    left = _read(sku)
    if left < qty:
        return False
    _write(sku, left - qty)
    _reservations[order_id] = (sku, qty)
    return True


def cancel(order_id):
    """Give the pieces back. Safe to call for unknown orders."""
    found = _reservations.get(order_id)
    if not found:
        return False
    sku, qty = found
    _write(sku, _read(sku) + qty)
    _reservations.pop(order_id, None)
    return True
