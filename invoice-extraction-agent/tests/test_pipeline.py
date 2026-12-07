import json

from invoice_extraction import eval as ev, review
from invoice_extraction.pipeline import DATA, run

GOOD = dict(invoice_number="A1", vendor="V", invoice_date="2026-01-01",
            line_items=[dict(quantity=1, unit_price=100, amount=100)], subtotal=100, total=100)
BAD = {**GOOD, "total": 999}


def fake(*answers):
    it = iter(answers)
    calls = []

    def ex(text, fails=None):
        calls.append(fails)
        return next(it), (10, 5)
    ex.calls = calls
    return ex


def test_accept_first_try(tmp_path):
    ex = fake(GOOD)
    r = run("t", ex, "x", tmp_path)
    assert r["status"] == "accepted" and len(ex.calls) == 1
    assert (tmp_path / "accepted" / "x.json").exists()


def test_retry_then_accept(tmp_path):
    ex = fake(BAD, GOOD)
    r = run("t", ex, "x", tmp_path)
    assert r["status"] == "accepted" and r["tokens"] == [20, 10]
    assert ex.calls[0] is None and "total_mismatch" in ex.calls[1][0]


def test_two_failures_go_to_review(tmp_path):
    ex = fake(BAD, BAD, GOOD)
    r = run("t", ex, "x", tmp_path)
    assert r["status"] == "review" and len(ex.calls) == 2 and len(r["attempts"]) == 2
    assert [q["name"] for q in review.queue(tmp_path)] == ["x"]


def test_schema_error_flagged(tmp_path):
    r = run("t", fake({"total": "abc"}, {"total": "abc"}), "x", tmp_path)
    assert r["status"] == "review"


def test_samples_have_ground_truth():
    txt = sorted((DATA / "invoices").glob("*.txt"))
    assert len(txt) == 10
    for p in txt:
        e = json.loads(p.with_suffix(".expected.json").read_text())
        assert e["expect"] in ("accept", "review")


def test_score_flags_confident_wrong():
    res = {"status": "accepted", "attempts": [{"data": {"total": 5}}], "tokens": [1, 1]}
    s = ev.score(res, {"expect": "accept", "truth": {"total": 6}})
    assert s["wrong"] and s["ok"]
