"""JSON file storage for orders.

The seed file is never modified. On first use it is copied to a runtime file,
and all writes go to the runtime file, so `reset()` restores the seed data.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from .models import Order

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SEED_PATH = DATA_DIR / "orders.seed.json"
RUNTIME_PATH = DATA_DIR / "orders.runtime.json"


class OrderStore:
    def __init__(self, path: Path = RUNTIME_PATH, seed_path: Path = SEED_PATH) -> None:
        self.path = Path(path)
        self.seed_path = Path(seed_path)
        if not self.path.exists():
            self.reset()

    def reset(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.seed_path, self.path)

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
