# Invoice Agent

[![tests](https://github.com/dassi-git/invoice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/dassi-git/invoice-agent/actions/workflows/ci.yml)

An AI agent for an organization's invoices and expenses. It reads invoices and receipts (PDF or photo), extracts the data into a fixed structure, checks the arithmetic, the VAT, the supplier's VAT ID and the Israeli allocation-number rule (חשבוניות ישראל) in code, flags duplicate invoices and unusual amounts, reconciles a bank statement against the invoices, lets a person approve a flagged invoice with a note, builds a monthly Excel report, and answers questions in Hebrew such as "כמה הוצאנו על תוכנה ברבעון?".

**Try it without an API key:** the model's real output for the sample invoices is stored in `samples/extractions/`, so `docker compose up` (or `python app.py`) runs the whole flow on them for free. A key is needed only for new files and for questions.

![The invoices tab after a run: all invoices with their status, and the 7 that need review with the reason](docs/screenshot.png)

## Results

Measured on 36 dummy invoices against a file of correct answers (`scripts/measure.py`):

- 30 regular Hebrew invoices: 25 PDF, 3 clean images, 2 tilted and blurred phone-style photos. Every tax invoice above the allocation threshold prints an allocation number, except one planted rent invoice.
- 6 harder ones (`scripts/make_hard_samples.py`): a 2-page invoice whose totals are only on page 2, an English invoice in US dollars from a foreign software supplier with no VAT, a receipt from a VAT-exempt small business (עוסק פטור), a poor grey scan (low resolution, noise, a dark edge, heavy JPEG compression), a dim phone photo taken at an angle, and an invoice whose VAT ID has two digits swapped.

| | |
|---|---|
| Fields extracted correctly | **737 / 740 (99.6%)**, including all 4 allocation numbers |
| The 6 harder invoices | **210 / 210** fields correct |
| Planted problems caught | **7 / 7** (wrong total, wrong VAT rate, unusual amount, 2 duplicates, invalid VAT ID, missing allocation number) |
| Bank reconciliation | **3 / 3** planted cases found (an unpaid invoice, an invoice paid twice, a payment with no invoice), 31 payments matched |
| False alarms | **0** (the dollar invoice and the exempt receipt are not flagged for "missing" VAT) |
| Cost | **$0.52** for 33 invoices with the Batch API (about 1.6¢ each, half the normal price), and $0.07 for the 4 that changed when allocation numbers were added; re-runs cost $0 thanks to the cache |

The 3 misses are all the expense **category** of the same computer-repair supplier: the model chose "office" and the answer file says "suppliers". Both are reasonable, so the category list itself is ambiguous there. The prompt was deliberately **not** tuned to fit these invoices: tuning on the test set would make the number look better without making the agent better. (An earlier run on 35 invoices got 715/717; this supplier's category is where the runs differ.)

All the invoices are computer-generated, including the "scan" and the "photos", which are simulated with image filters. There is one harder invoice of each kind, so they show that each case works, not an accuracy rate for it. Real scans, handwriting and creased paper were not tested and would likely score lower.

## How it works

```
PDF / image ──► Claude (vision + structured output) ──► Invoice (Pydantic)
                                                            │
             code only, no model: ◄─────────────────────────┘
             arithmetic + VAT check ─► duplicates ─► unusual amounts ─► SQLite
                                                                          │
             Hebrew question ──► Claude picks 1 of 6 functions ──► SQL ──┴──► answer / Excel report
```

1. **Extraction:** each file is sent to Claude as a PDF document or an image. The response is constrained to a Pydantic schema (structured outputs): supplier, VAT ID, invoice number, date, line items, subtotal, VAT, total and an expense category, classified in the same call at no extra cost.
2. **Checks, in code:** quantity × unit price = line total; sum of lines = subtotal; subtotal × 18% = VAT (the rate is in `config.py`; checked only on shekel tax invoices, not on receipts or foreign-currency invoices); subtotal + VAT = total; the supplier's VAT ID passes the Israeli check digit; the date is valid and not in the future; a shekel tax invoice above the allocation threshold that was in force on its date has an allocation number, or else its VAT can't be deducted. An invoice that fails is marked *needs review* with a message that shows the numbers, e.g. `429.86 + VAT 77.37 = 507.23, but the printed total is 607.23`.
3. **Across invoices:** same supplier VAT ID and same invoice number = a duplicate. An amount 8 times or more above the supplier's median = unusual.
4. **Storage:** SQLite, with each problem as its own row.
5. **A person decides:** a flagged invoice stays *needs review* until someone approves it in the interface with a required note (e.g. "the supplier sent a corrected invoice"). The approval is stored with the exact data that was approved, so if a re-extraction changes the invoice, it goes back to review.
6. **Bank reconciliation:** a bank statement (CSV, as exported from the bank) is matched against the invoices: what was paid, what wasn't, what was paid twice, and payments with no invoice.
7. **Questions in Hebrew** and a **monthly Excel report** (right-to-left, 4 sheets: by category, by supplier, all invoices, needs review).

![The bank reconciliation tab: one unpaid invoice, one paid twice, one payment with no invoice](docs/screenshot-bank.png)

![The Hebrew question tab: the plan the model chose, and the answer computed in SQL, with shekels and dollars kept apart](docs/screenshot-ask.png)

## Design decisions

**The model never computes money.** For questions, Claude returns only a plan: one function from a closed list of six, its parameters, and a sentence explaining how it understood the question. SQL computes the answer. The plan's schema allows only those six names (plus `unsupported` for questions like "what's the weather tomorrow?"), and a test checks that. A wrong number in a financial report is a business problem, not just a bug, and code can compute a sum with certainty, while a model can only estimate it.

**The model must not fix the invoice.** The extraction prompt tells it to copy every amount exactly as printed, even when the total is wrong. Code checks the arithmetic, so a "helpful" correction by the model would hide a real error. In the run above, the planted invoice with a total 100 ₪ too high was extracted as printed and then flagged by the check.

**Thresholds come from data.** The first rule flagged an amount 3× the supplier's median. The offline tests showed it flagged 3 valid invoices: for a taxi company, one ride versus several rides is already a 5× difference. After measuring the ratios, the threshold is 8×, with the reasoning written next to it in the code. In a real organization it would be calibrated per supplier from its history.

**Rules are tested before money is spent.** The checks run first on the correct-answer file, with no API calls, and must flag exactly the planted problems and nothing else. Only then is the paid extraction run.

**Regulation is data, with its source.** Since May 2024 a tax invoice above a threshold needs an allocation number from the Tax Authority, or the buyer can't deduct its VAT. The threshold has dropped in steps (25,000 ₪, 20,000, 10,000, and 5,000 since June 2026, before VAT), so it lives in `config.py` as a dated table with its sources, and each invoice is checked against the threshold that applied *on its date*. When the rule changes again, only that table changes. The message says what it costs: the VAT amount that won't be deducted.

**Reconciliation doesn't guess.** A payment matches an invoice only if the amount is equal to the agora, the payment is after the invoice and within 90 days, and the supplier's name is in the bank description. Without the name, it matches only when exactly one invoice fits, because choosing between two invoices of the same amount would be a guess. A duplicate invoice is one debt, not two. A dollar invoice isn't compared (the bank paid it in shekels at an unknown rate) and a receipt not found in the bank is listed as paid in cash or by card, not as unpaid. In the sample, the invoice paid twice is the same one the supplier sent twice, which is how double payments usually happen.

**A check digit catches misread digits.** An Israeli VAT ID has a check digit, so one wrong digit, or two neighbouring digits swapped, fails a simple calculation. That is exactly the kind of mistake a bad scan or a typo makes, and the model can't notice it, because the number looks normal. The check is code, not a prompt. The sample generator first produced random IDs, and 12 of 13 failed this check, so the samples were fixed before the rule was turned on, to keep the false-alarm count honest.

**Bad model output is retried, not trusted.** If the response doesn't match the schema (`schema_enforcement_failed`, or JSON that Pydantic rejects), it is thrown away and the invoice is sent once more. A refusal is not retried. Either way the failed attempt's cost is still counted, and an invoice that fails twice is listed as failed without stopping the others. These paths are tested with a fake client, so they don't need the API to be tested.

**Month-end volume at half price.** `scripts/extract_batch.py` sends every new invoice through the Message Batches API, which costs 50% less and usually finishes within minutes. Results go into the same cache, so the normal run afterwards reads them for free. If the script stops, running it again resumes the same batch.

**Tests run on the model's real output too.** `scripts/measure.py` stores what the model actually extracted in `samples/extractions/`. A test then runs the whole pipeline on that output with the API blocked, and checks that the rules catch exactly the 7 planted problems and that accuracy stays at 99% or more. So a change to a rule is checked against real model output, including its mistakes, not only against the answer file.

**Checked in the browser, not only in tests.** All the tests passed, but a screenshot of the interface showed that in right-to-left mode the table headers did not line up with their columns, the status was shown in English, and 247.8 was missing its last zero. These were fixed and checked again with a new screenshot. The same check on the approval panel found its list of invoices aligned left-to-right; that was fixed too.

**Currencies are never added together.** Every sum is grouped by currency. The total is in shekels, and a dollar amount is shown next to it, not converted, because there is no exchange rate in the data and a guessed rate would make the total wrong. "How much did we spend on software in December?" returns one row in ₪ and one in USD.

**Cost is shown before and after.** Before a run the agent says how many files are new and what they should cost, based on the measured average. After the run it reports the actual cost. Each extraction is cached by the SHA-256 of the file's content, not by its name, so a replaced file with the same name is read again. This was a real bug found while testing, and a test now covers it. A file that fails is recorded and does not stop the batch.

## Setup

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

To use an API key instead, copy `.env.example` to `.env` and put the key there. `.env` is in `.gitignore`.

With Docker instead:

```bash
docker compose up --build      # then open http://localhost:7860
```

The container runs as a non-root user, listens only on localhost, keeps the database in a named volume, and reads the key from `.env` if there is one.

Behind a network filter that adds its own HTTPS certificate (such as NetFree), `truststore` makes Python use the Windows certificate store, so the API connection works.

## Usage

```bash
.venv\Scripts\python app.py                                     # web interface
.venv\Scripts\python scripts\make_samples.py                    # create the 30 dummy invoices + answers
.venv\Scripts\python scripts\make_hard_samples.py               # add the 6 harder ones (inv_31-36)
.venv\Scripts\python scripts\make_bank_statement.py              # sample bank statement + its planted cases
.venv\Scripts\python scripts\reconcile.py                       # bank reconciliation (sample statement, or a CSV path)
.venv\Scripts\python scripts\extract_batch.py                   # extract new files with the Batch API, half price
.venv\Scripts\python scripts\measure.py                         # full run + accuracy report (reports/measure.md)
.venv\Scripts\python scripts\ask.py "כמה מע\"מ שילמנו בדצמבר?"   # one question
.venv\Scripts\python scripts\report.py 2026-11                   # monthly Excel report
.venv\Scripts\python -m pytest                                  # tests (no API calls)
.venv\Scripts\python -m ruff check .                             # lint
```

GitHub Actions runs on every push (`.github/workflows/ci.yml`), without an API key: lint, the tests, and a Docker build that starts the container and checks that the interface answers.

## Project layout

```
invoice_agent/
  models.py     Invoice schema (Pydantic)
  extract.py    PDF / image → Invoice with Claude (retry on bad output)
  batch.py      the same with the Message Batches API, half price
  validate.py   arithmetic, VAT, VAT ID check digit, date, allocation number
  anomalies.py  duplicates and unusual amounts
  db.py         SQLite, manual approvals
  reconcile.py  bank statement ↔ invoices
  pipeline.py   cache, cost estimate, full run
  queries.py    the closed list of six query functions (SQL)
  ask.py        Hebrew question → plan → query
  report.py     monthly Excel report
app.py          Gradio interface
config.py       VAT rate, model, average cost per invoice
samples/        36 dummy invoices + expected.json + extractions/ (the model's recorded output) + bank_statement.csv
scripts/        sample generators, batch extraction, measurement, command-line tools
tests/          119 tests, no API calls
docs/           screenshots
Dockerfile, compose.yaml
```

## Data

All suppliers, VAT IDs and amounts are invented. No real invoice is included.

Model: Claude Opus 5.6 (`claude-opus-5-6`). Its use requires 30-day data retention on the account.
