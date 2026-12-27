# Milaan

Checks supplier invoices against orders and deliveries, shows what doesn't match, and leaves the decision to a person.

![An invoice with a changed bank account circled](docs/screens/desktop-changed-bank.png)

Milaan opens each emailed invoice and compares it with the company's own records. Figures that agree get a tick, and problems get a numbered circle.
An AI can read difficult pages and suggest what to do next. It cannot approve, pay, send email or change a record.

**All data is made up:** the company, suppliers, invoices and planted problems.

## Results
56 test invoices, 32 with a planted problem. Two of the five invoice designs were never seen while writing the simple reader.

| Measure | Without AI | If every page were read perfectly |
|---|---|---|
| Problems flagged | 32 of 32 | 32 of 32 |
| Good invoices flagged by mistake | **12 of 24** | 0 of 24 |
| Right next step suggested | 36 of 56 | 52 of 56 |
| Bad invoices it would have approved | 0 | 0 |
| Values read correctly: known designs, new designs, scans | 100%, 57.1%, 7.6% | 100% |

**The AI has not been measured yet.** The last column is not an AI result. It shows how the checks do when nothing is misread.

- Without AI, Milaan is safe but annoying: it flags anything it can't read, including half the good invoices.
- The checks are not the weak part. Reading is.
- The 4 wrong next steps in the last column are cases explained only in a staff note, which plain code can't understand. That is the job left for the AI.

## How the AI is kept safe
- It sees a picture of the page, so text hidden inside the file never reaches it.
- Its reader has no "approved" field and no tools.
- Its helper can only look things up. Any other request is refused and logged.
- A possible fraud always means "hold", whatever the AI suggests.
- If the AI fails, the plain rules answer.

These rules are tested with a stand-in that gives bad answers on purpose. That proves the limits hold. It does not show how good the real AI is.

## Limits
- I designed both the problems and the checks, so real invoices would be harder.
- Only the first page of an invoice is read. Longer ones get a warning.
- There are no logins, no second approver and no link to Tally or a bank.
- It runs on one computer. Don't put it online as it is, because everyone would share one inbox.

## Run it
Needs [uv](https://docs.astral.sh/uv/).

    uv run fastapi run --host 127.0.0.1 --port 8020     # then open http://localhost:8020
    uv run pytest -n 4                                  # browser tests need Google Chrome
    uv run python -m milaan.evaluate                    # repeat the scores
    uv run python -m milaan.evaluate --ai               # score the AI: needs a key and costs money
    uv run python -m milaan.generate                    # make the sample invoices again

## Files
| Path | Purpose |
|---|---|
| `milaan/document.py` | Opens the email, separates visible text from hidden text |
| `milaan/simple_reader.py`, `milaan/ai.py` | Two readers: patterns, and AI |
| `milaan/checks.py`, `milaan/gst.py` | Every check, in plain code |
| `milaan/my_check.py` | A place for your own check |
| `milaan/agent.py` | The AI helper, its look-up tools and the rule it can't break |
| `milaan/desk.py` | Decisions, payment list and log (SQLite) |
| `milaan/marks.py` | Where the ticks and circles go |
| `milaan/generate.py`, `milaan/layouts.py` | Make the sample invoices |
| `milaan/evaluate.py` | Scores everything |
| `app/`, `web/` | Backend (FastAPI) and screen |
| `docs/research.md` | The problem, existing tools and an honest comparison |

Built with help from an AI coding assistant.
