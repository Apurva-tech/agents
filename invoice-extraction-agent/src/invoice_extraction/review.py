"""Review queue: records code could not confirm."""
import json

from .pipeline import RESULTS


def queue(root=RESULTS) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((root / "review").glob("*.json"))]


def show(root=RESULTS) -> None:
    items = queue(root)
    for r in items:
        a = r["attempts"][-1]
        print(f"{r['name']}  total={a['data'].get('total')}")
        for f in a["fails"]:
            print(f"   - {f}")
    print(f"{len(items)} awaiting review")
