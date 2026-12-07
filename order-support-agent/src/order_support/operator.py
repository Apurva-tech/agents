"""Human operator: python -m order_support.operator [list | approve ID | reject ID [note] | tickets]

The approver name is taken from --as NAME (default: operator).
"""

import argparse

from .api import RefundNotAllowed
from .app import build_desk
from .desk import DeskError


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="operator")
    p.add_argument("--as", dest="approver", default="operator")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("tickets")
    sub.add_parser("approve").add_argument("approval_id")
    r = sub.add_parser("reject")
    r.add_argument("approval_id")
    r.add_argument("note", nargs="?", default="")
    args = p.parse_args(argv)
    desk = build_desk()

    try:
        if args.cmd == "list":
            pending = desk.list_pending()
            for a in pending:
                print(f"{a.approval_id}  {a.order_id}  {a.customer_id}  ${a.amount_cents / 100:.2f}  {a.reason}")
            print(f"{len(pending)} pending")
        elif args.cmd == "tickets":
            for t in desk.list_tickets():
                print(f"{t.ticket_id}  {t.order_id or '-'}  {t.customer_id}  {t.summary}")
        elif args.cmd == "approve":
            rf = desk.approve(args.approval_id, approver=args.approver)
            print(f"Refunded ${rf.amount_cents / 100:.2f} ({rf.refund_id})")
        elif args.cmd == "reject":
            desk.reject(args.approval_id, approver=args.approver, note=args.note)
            print("Rejected")
    except (DeskError, RefundNotAllowed) as e:
        raise SystemExit(f"Error: {e}")


if __name__ == "__main__":
    main()
