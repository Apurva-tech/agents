"""Run all samples across models, score, cache (reruns are free; delete a cache file to redo)."""
import json

from .extract import make_extractor
from .pipeline import DATA, RESULTS, run

MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5"]


def _result(model, p, ex):
    out = RESULTS / "eval" / model
    for s in ("accepted", "review"):
        c = out / s / f"{p.stem}.json"
        if c.exists():
            return json.loads(c.read_text())
    return run(p.read_text(), ex(), p.stem, out)


def score(res, exp):
    final = res["attempts"][-1]["data"]
    truth = exp.get("truth", {})
    acc = res["status"] == "accepted"
    hits = sum(final.get(k) == v for k, v in truth.items())
    wrong = acc and (exp["expect"] == "review" or final.get("total") != truth.get("total"))
    return dict(ok=res["status"] == exp["expect"] or (acc and exp["expect"] == "accept"),
                hits=hits, n=len(truth), wrong=wrong, retry=len(res["attempts"]) > 1, tok=sum(res["tokens"]))


def main(models=MODELS):
    files = sorted((DATA / "invoices").glob("*.txt"))
    print(f"{'model':<20}{'decision':>9}{'fields':>8}{'WRONG':>7}{'retries':>8}{'tokens':>8}")
    for m in models:
        ex = lambda m=m: make_extractor(m)
        S = [score(_result(m, p, ex), json.loads(p.with_suffix(".expected.json").read_text())) for p in files]
        print(f"{m:<20}{sum(s['ok'] for s in S):>6}/{len(S)}"
              f"{sum(s['hits'] for s in S):>5}/{sum(s['n'] for s in S)}"
              f"{sum(s['wrong'] for s in S):>7}{sum(s['retry'] for s in S):>8}{sum(s['tok'] for s in S):>8}")
