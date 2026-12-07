"""Wiring shared by the chat, operator and demo commands."""

from datetime import datetime, timezone
from pathlib import Path

from .api import OrderAPI
from .desk import DESK_PATH, SupportDesk
from .store import RUNTIME_PATH, OrderStore


def build_desk(data_dir: Path | None = None) -> SupportDesk:
    """Desk over the runtime files (or fresh ones in `data_dir`), seed dates moved to today."""
    orders = data_dir / "orders.json" if data_dir else RUNTIME_PATH
    desk = data_dir / "desk.json" if data_dir else DESK_PATH
    store = OrderStore(orders, rebase_to=datetime.now(timezone.utc))
    return SupportDesk(OrderAPI(store), path=desk)
