# Invoice extraction agent

Practice pipeline: turn messy invoice text into structured records.

**Ask:** text in, validated record out. Anything doubtful goes to a human review queue.

**Shape:** fixed pipeline, not an agent loop. The model does one job (fill a schema). Code does everything else.

**Key risk:** a confident wrong amount. The model never decides whether the numbers are right. Code recomputes totals from line items and flags any mismatch.

## Flow

```
invoice text
  → extract   model fills the fixed schema (forced tool call, no free text)
  → validate  code checks (below)
  → pass      save to data/results/accepted/
  → fail      retry once, feeding back the exact failed checks
       → pass save
       → fail flag for review (data/results/review/), keep both attempts
```

At most 2 model calls per invoice. Review is the default outcome whenever code cannot confirm the record.

## Schema (money in integer cents, one currency)

| Field | Notes |
|---|---|
| `invoice_number` | required, non-empty |
| `vendor` | required |
| `invoice_date` | required, ISO date |
| `due_date` | optional, must be >= invoice_date |
| `currency` | 3-letter code |
| `line_items[]` | `description`, `quantity`, `unit_price`, `amount` |
| `subtotal`, `tax`, `shipping`, `discount`, `total` | as stated on the invoice |

The model copies the numbers as printed. It never computes them.

## Validation rules (`validate.py`, all in code)

Each failure gets a code, used in the retry prompt and the review queue.

| Code | Check |
|---|---|
| `missing_field` | required fields present and non-empty |
| `bad_date` | dates parse; due date not before invoice date |
| `line_math` | `quantity × unit_price = amount` per line (±1 cent) |
| `subtotal_mismatch` | `sum(line amounts) = subtotal` |
| `total_mismatch` | `subtotal + tax + shipping − discount = total` |
| `negative_amount` | no negative values except discount handling |

Tolerance is 1 cent. The code never "fixes" a number, it only accepts or flags.

## Token budget (paid subscription, keep it low)

- Prompt is short: schema lives in the tool definition, not repeated in prose.
- Invoices are short synthetic text; no few-shot examples unless an eval proves they help.
- Retry sends only the failed check codes plus the original text, not the full first answer.
- Output is the tool call only, with a low `max_tokens` cap.
- Tests and validation use no model. Only the eval spends tokens, and it caches results so reruns are free.
- Compare Haiku 5.5 (small) and Sonnet 5.5 (large) on the same 10 files once, store the results, and only rerun on change.

## Sample data (10 synthetic invoices)

Each `data/invoices/NN_name.txt` has a ground-truth `NN_name.expected.json` (or `expect: review` plus the expected failure code).

| # | Case | Expected outcome |
|---|---|---|
| 01 | Clean, tidy layout | accept |
| 02 | Clean, tax and shipping | accept |
| 03 | **Line items do not match total** (first test) | review: `total_mismatch` |
| 04 | Line amount wrong (qty × price) | review: `line_math` |
| 05 | Messy OCR-style text, odd spacing | accept |
| 06 | Missing invoice number | review: `missing_field` |
| 07 | Unparseable date (`31/02/2026`) | review: `bad_date` |
| 08 | Discount applied, total correct | accept |
| 09 | Total missing, only line items | review (cannot confirm) |
| 10 | Fixable on retry (ambiguous layout) | accept after retry |

## Evaluation

Score per model: field accuracy vs ground truth, correct accept/review decision, **confident wrong amounts** (accepted but amount differs from truth; target is 0), retry rate, tokens used, cost.

The headline metric is confident wrong amounts, not raw accuracy. A model that flags more and accepts nothing wrong beats a more accurate one that lets a wrong total through.

## Layout

```
data/invoices/               sample invoices + expected JSON
data/results/                run output: accepted/, review/, eval cache (gitignored)
src/invoice_extraction/
  models.py                  Invoice schema (pydantic, integer cents)
  validate.py                check_invoice() returns a list of failure codes
  extract.py                 one model call, forced tool use, model name as parameter
  pipeline.py                extract → validate → retry once → save or flag
  review.py                  review queue helpers
  eval.py                    run all samples across models, score, cache
tests/
```

## Phases

- [x] 1. Schema, validation rules, sample invoices, tests (no model, no tokens)
- [x] 2. Extraction call and fixed pipeline with retry, tested with a fake model
- [x] 3. Review queue and CLI
- [x] 4. Eval: Haiku 5.5 vs Sonnet 5.5, results table

## Setup and usage

```
py -m venv .venv; .venv\Scripts\pip install -e ".[dev]"
copy .env.example .env      # then paste ANTHROPIC_API_KEY
.venv\Scripts\python -m pytest                       # no tokens
.venv\Scripts\python -m invoice_extraction run [files] [--model M]
.venv\Scripts\python -m invoice_extraction review    # flagged queue
.venv\Scripts\python -m invoice_extraction eval      # cached; delete data/results/eval to redo
```

## Eval results (10 samples, 2026-12-07)

| Model | Decision correct | Fields | Confident wrong | Retries | Tokens |
|---|---|---|---|---|---|
| claude-haiku-5-5 | 10/10 | 20/20 | 0 | 5 | 24180 |
| claude-sonnet-5-5 | 10/10 | 20/20 | 0 | 5 | 22815 |

Both models behave the same on this set: the 5 retries are the 5 deliberately broken invoices, which stay in review after retry because the data itself is wrong. The set is too easy to separate the models; harder invoices are the next step. Sonnet 5.5 rejects forced `tool_choice`, so `extract.py` falls back to auto. Dollar cost is not computed (tokens only).

## Open design questions

- Retry escalation to the larger model: decided no (same model). The eval shows no gain from escalation on this set.
- Handling of rounding on tax per line vs per invoice (start with per invoice, 1 cent tolerance).
