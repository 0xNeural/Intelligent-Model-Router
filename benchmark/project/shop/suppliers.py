"""Suppliers service."""


class SuppliersError(Exception):
    pass


class SuppliersService:
    def __init__(self):
        self._rows = {}
        self._next = 1

    def create(self, data):
        """Create for suppliers."""
        key = self._next
        self._next += 1
        self._rows[key] = {**data, "id": key, "active": True}
        return key

    def update(self, data):
        """Update for suppliers."""
        if data.get("id") not in self._rows:
            raise SuppliersError("unknown id")
        self._rows[data["id"]].update(data)
        return self._rows[data["id"]]

    def archive(self, data):
        """Archive for suppliers."""
        self._rows[data["id"]]["active"] = False

    def restore(self, data):
        """Restore for suppliers."""
        self._rows[data["id"]]["active"] = True

    def find(self, data):
        """Find for suppliers."""
        return self._rows.get(data["id"])

    def list_active(self, data=None):
        """List active for suppliers."""
        return [r for r in self._rows.values() if r["active"]]

    def export(self, data=None):
        """Export for suppliers."""
        header = sorted({k for r in self._rows.values() for k in r})
        return [header] + [[r.get(k, "") for k in header] for r in self._rows.values()]

    def stats(self, data=None):
        """Stats for suppliers."""
        active = sum(r["active"] for r in self._rows.values())
        return {"total": len(self._rows), "active": active}
