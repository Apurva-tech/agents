"""Minimal chat for a live check: python -m order_support.chat cust_alice"""

import sys

from .agent import OrderSupportAgent
from .api import OrderAPI
from .desk import SupportDesk
from .store import OrderStore


def main() -> None:
    customer = sys.argv[1] if len(sys.argv) > 1 else "cust_alice"
    agent = OrderSupportAgent(SupportDesk(OrderAPI(OrderStore())), customer)
    print(f"Chatting as {customer}. Ctrl-D to quit.")
    while True:
        try:
            msg = input("you> ").strip()
        except EOFError:
            break
        if msg:
            reply = agent.respond(msg)
            print(f"agent ({agent.intent.value})> {reply}")


if __name__ == "__main__":
    main()
