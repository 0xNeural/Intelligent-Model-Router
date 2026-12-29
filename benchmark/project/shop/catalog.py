"""Catalog service."""


class CatalogError(Exception):
    pass


class CatalogService:
    def __init__(self):
        self._rows = {}
        self._next = 1

    def create(self, data):
        """Create for catalog."""
        key = self._next
        self._next += 1
        self._rows[key] = {**data, "id": key, "active": True}
        return key

    def update(self, data):
        """Update for catalog."""
        if data.get("id") not in self._rows:
            raise CatalogError("unknown id")
        self._rows[data["id"]].update(data)
        return self._rows[data["id"]]

    def archive(self, data):
        """Archive for catalog."""
        self._rows[data["id"]]["active"] = False

    def restore(self, data):
        """Restore for catalog."""
        self._rows[data["id"]]["active"] = True

    def find(self, data):
        """Find for catalog."""
        return self._rows.get(data["id"])

    def list_active(self, data=None):
        """List active for catalog."""
        return [r for r in self._rows.values() if r["active"]]

    def export(self, data=None):
        """Export for catalog."""
        header = sorted({k for r in self._rows.values() for k in r})
        return [header] + [[r.get(k, "") for k in header] for r in self._rows.values()]

    def stats(self, data=None):
        """Stats for catalog."""
        active = sum(r["active"] for r in self._rows.values())
        return {"total": len(self._rows), "active": active}
