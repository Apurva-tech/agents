from datetime import datetime, timezone

import pytest

from order_support.api import OrderAPI
from order_support.store import SEED_PATH, OrderStore

# Fixed clock so the 30-day window is deterministic against the seed data.
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    return OrderStore(path=tmp_path / "orders.json", seed_path=SEED_PATH)


@pytest.fixture
def api(store):
    return OrderAPI(store, clock=lambda: NOW)
