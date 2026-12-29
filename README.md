# Invoice Agent

[![tests](https://github.com/dassi-git/invoice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/dassi-git/invoice-agent/actions/workflows/ci.yml)

An AI agent for an organization's invoices and expenses. It reads invoices and receipts (PDF or photo), extracts the data into a fixed structure, checks the arithmetic and the VAT in code, flags duplicate invoices and unusual amounts, builds a monthly Excel report, and answers questions in Hebrew such as "כמה הוצאנו על תוכנה ברבעון?".

![The invoices tab after a run: all invoices with their status, and the 5 that need review with the reason](docs/screenshot.png)

## Results

Measured on 35 dummy invoices against a file of correct answers (`scripts/measure.py`):

- 30 regular Hebrew invoices: 25 PDF, 3 clean images, 2 tilted and blurred phone-style photos.
- 5 harder ones (`scripts/make_hard_samples.py`): a 2-page invoice whose totals are only on page 2, an English invoice in US dollars from a foreign software supplier with no VAT, a receipt from a VAT-exempt small business (עוסק פטור), a poor grey scan (low resolution, noise, a dark edge, heavy JPEG compression), and a dim phone photo taken at an angle.

| | |
|---|---|
| Fields extracted correctly | **715 / 717 (99.7%)** |
| The 5 harder invoices | **191 / 191** fields correct |
| Planted problems caught | **5 / 5** (wrong total, wrong VAT rate, unusual amount, 2 duplicates) |
| False alarms | **0** (the dollar invoice and the exempt receipt are not flagged for "missing" VAT) |
| Cost | **$1.10** for 35 invoices (about 3¢ each); re-runs cost $0 thanks to the cache |

The 2 misses are both the expense **category** of a computer-repair supplier: the model chose "office" and the answer file says "suppliers". Both are reasonable, so the category list itself is ambiguous there. The prompt was deliberately **not** tuned to fit these 30 invoices: tuning on the test set would make the number look better without making the agent better.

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
2. **Checks, in code:** quantity × unit price = line total; sum of lines = subtotal; subtotal × 18% = VAT (the rate is in `config.py`; checked only on shekel tax invoices, not on receipts or foreign-currency invoices); subtotal + VAT = total. An invoice that fails is marked *needs review* with a message that shows the numbers, e.g. `429.86 + VAT 77.37 = 507.23, but the printed total is 607.23`.
3. **Across invoices:** same supplier VAT ID and same invoice number = a duplicate. An amount 8 times or more above the supplier's median = unusual.
4. **Storage:** SQLite, with each problem as its own row.
5. **Questions in Hebrew** and a **monthly Excel report** (right-to-left, 4 sheets: by category, by supplier, all invoices, needs review).

![The Hebrew question tab: the plan the model chose, and the answer computed in SQL, with shekels and dollars kept apart](docs/screenshot-ask.png)

## Design decisions

**The model never computes money.** For questions, Claude returns only a plan: one function from a closed list of six, its parameters, and a sentence explaining how it understood the question. SQL computes the answer. The plan's schema allows only those six names (plus `unsupported` for questions like "what's the weather tomorrow?"), and a test checks that. A wrong number in a financial report is a business problem, not just a bug, and code can compute a sum with certainty, while a model can only estimate it.

**The model must not fix the invoice.** The extraction prompt tells it to copy every amount exactly as printed, even when the total is wrong. Code checks the arithmetic, so a "helpful" correction by the model would hide a real error. In the run above, the planted invoice with a total 100 ₪ too high was extracted as printed and then flagged by the check.

**Thresholds come from data.** The first rule flagged an amount 3× the supplier's median. The offline tests showed it flagged 3 valid invoices: for a taxi company, one ride versus several rides is already a 5× difference. After measuring the ratios, the threshold is 8×, with the reasoning written next to it in the code. In a real organization it would be calibrated per supplier from its history.

**Rules are tested before money is spent.** The checks run first on the correct-answer file, with no API calls, and must flag exactly the planted problems and nothing else. Only then is the paid extraction run.

**Checked in the browser, not only in tests.** All the tests passed, but a screenshot of the interface showed that in right-to-left mode the table headers did not line up with their columns, the status was shown in English, and 247.8 was missing its last zero. These were fixed and checked again with a new screenshot.

**Currencies are never added together.** Every sum is grouped by currency. The total is in shekels, and a dollar amount is shown next to it, not converted, because there is no exchange rate in the data and a guessed rate would make the total wrong. "How much did we spend on software in December?" returns one row in ₪ and one in USD.

**Cost is shown before and after.** Before a run the agent says how many files are new and what they should cost, based on the measured average. After the run it reports the actual cost. Each extraction is cached by the SHA-256 of the file's content, not by its name, so a replaced file with the same name is read again. This was a real bug found while testing, and a test now covers it. A file that fails is recorded and does not stop the batch.

## Setup

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

To use an API key instead, copy `.env.example` to `.env` and put the key there. `.env` is in `.gitignore`.

Behind a network filter that adds its own HTTPS certificate (such as NetFree), `truststore` makes Python use the Windows certificate store, so the API connection works.

## Usage

```bash
.venv\Scripts\python app.py                                     # web interface
.venv\Scripts\python scripts\make_samples.py                    # create the 30 dummy invoices + answers
.venv\Scripts\python scripts\make_hard_samples.py               # add the 5 harder ones (inv_31-35)
.venv\Scripts\python scripts\measure.py                         # full run + accuracy report (reports/measure.md)
.venv\Scripts\python scripts\ask.py "כמה מע\"מ שילמנו בדצמבר?"   # one question
.venv\Scripts\python scripts\report.py 2026-11                   # monthly Excel report
.venv\Scripts\python -m pytest                                  # tests (no API calls)
```

The tests also run on GitHub Actions on every push (`.github/workflows/ci.yml`), without an API key.

## Project layout

```
invoice_agent/
  models.py     Invoice schema (Pydantic)
  extract.py    PDF / image → Invoice with Claude
  validate.py   arithmetic and VAT checks
  anomalies.py  duplicates and unusual amounts
  pipeline.py   cache, cost estimate, full run, SQLite
  queries.py    the closed list of six query functions (SQL)
  ask.py        Hebrew question → plan → query
  report.py     monthly Excel report
app.py          Gradio interface
config.py       VAT rate, model, average cost per invoice
samples/        35 dummy invoices + expected.json
scripts/        sample generators, measurement, command-line tools
tests/          89 tests, no API calls
docs/           screenshots
```

## Data

All suppliers, VAT IDs and amounts are invented. No real invoice is included.

Model: Claude Opus 5.6 (`claude-opus-5-6`). Its use requires 30-day data retention on the account.
