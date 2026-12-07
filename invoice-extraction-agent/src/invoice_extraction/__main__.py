"""CLI: python -m invoice_extraction run [files] [--model M] | review | eval"""
import argparse
from pathlib import Path

from . import eval as ev, review
from .extract import make_extractor
from .pipeline import DATA, run

HAIKU = ev.MODELS[0]


def main():
    ap = argparse.ArgumentParser(prog="invoice_extraction")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="extract invoices (default: all samples)")
    r.add_argument("files", nargs="*", type=Path)
    r.add_argument("--model", default=HAIKU)
    sub.add_parser("review", help="list records awaiting review")
    sub.add_parser("eval", help="compare models on all samples")
    a = ap.parse_args()

    if a.cmd == "run":
        ex = make_extractor(a.model)
        for p in a.files or sorted((DATA / "invoices").glob("*.txt")):
            res = run(p.read_text(), ex, p.stem)
            print(f"{p.stem}: {res['status']}  tokens={sum(res['tokens'])}")
            for f in res["attempts"][-1]["fails"]:
                print(f"   - {f}")
    elif a.cmd == "review":
        review.show()
    else:
        ev.main()


if __name__ == "__main__":
    main()
