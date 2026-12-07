"""Fixed pipeline: extract -> validate -> retry once -> save or flag for review."""
import json
from pathlib import Path

from pydantic import ValidationError

from .models import Invoice
from .validate import check_invoice

DATA = Path(__file__).parents[2] / "data"
RESULTS = DATA / "results"


def run(text: str, extractor, name: str, out: Path | None = RESULTS) -> dict:
    attempts, tok, fails = [], [0, 0], None
    for _ in range(2):
        data, (i, o) = extractor(text, fails)
        tok = [tok[0] + i, tok[1] + o]
        try:
            fails = [f"{c}: {m}" for c, m in check_invoice(Invoice.model_validate(data))]
        except ValidationError as e:
            fails = [f"schema: {e.error_count()} invalid fields"]
        attempts.append({"data": data, "fails": fails})
        if not fails:
            break
    res = {"name": name, "status": "review" if fails else "accepted", "tokens": tok, "attempts": attempts}
    if out:
        p = out / res["status"] / f"{name}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, indent=1))
    return res
