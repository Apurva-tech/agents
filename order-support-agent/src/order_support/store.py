"""JSON file storage for orders.

The seed file is never modified. On first use it is copied to a runtime file,
and all writes go to the runtime file, so `reset()` restores the seed data.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from .models import Order

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SEED_PATH = DATA_DIR / "orders.seed.json"
SEED_AS_OF = datetime.fromisoformat("2026-12-07T12:00:00+00:00")  # dates in the seed are written relative to this
RUNTIME_PATH = DATA_DIR / "orders.runtime.json"


class OrderStore:
    def __init__(self, path: Path = RUNTIME_PATH, seed_path: Path = SEED_PATH,
                 rebase_to: datetime | None = None) -> None:
        """`rebase_to`: shift all seed dates so SEED_AS_OF becomes this time (keeps
        demo data fresh). Tests leave it None and use a fixed clock instead."""
        self.path = Path(path)
        self.seed_path = Path(seed_path)
        self.rebase_to = rebase_to
        if not self.path.exists():
            self.reset()

    def reset(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.rebase_to is None:
            shutil.copyfile(self.seed_path, self.path)
            return
        shift = self.rebase_to - SEED_AS_OF
        data = json.loads(self.seed_path.read_text(encoding="utf-8"))
        for o in data["orders"]:
            for obj, key in [(o, "delivered_at")] + [(r, "created_at") for r in o["refunds"]]:
                if obj.get(key):
                    obj[key] = (datetime.fromisoformat(obj[key]) + shift).isoformat()
        self._write(data)

    def _load_raw(self) -> list[dict]:
        with self.path.open(encoding="utf-8") as f:
            return json.load(f)["orders"]

    def all(self) -> list[Order]:
        return [Order.model_validate(o) for o in self._load_raw()]

    def get(self, order_id: str) -> Order | None:
        for o in self._load_raw():
            if o["order_id"] == order_id:
                return Order.model_validate(o)
        return None

    def save(self, order: Order) -> None:
        orders = self._load_raw()
        for i, o in enumerate(orders):
            if o["order_id"] == order.order_id:
                orders[i] = order.model_dump(mode="json")
                break
        else:
            raise KeyError(order.order_id)
        self._write({"orders": orders})

    def _write(self, data: dict) -> None:
        write_json_atomic(self.path, data)


def write_json_atomic(path: Path, data: dict) -> None:
    """Write to a temp file then rename, so a crash never leaves half a file."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
