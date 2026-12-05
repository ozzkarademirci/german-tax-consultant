# taxa

Local-first assistant that turns bank statements into a payment list for the German tax return (Steuererklärung).

> **Not tax advice.** Organizational aid only. Verify everything with a Steuerberater or ELSTER.

## Status

| Feature | State |
|---|---|
| Import bank **CSV**, archive the original, store transactions | Available |
| Summary CSV (`payee;date;amount;reason`) | Available |
| Import a **text PDF** describing a payment (receipt, invoice, payment/direct-debit notice) | Available |
| Categorize payments with a local LLM (Ollama), review and correct in a CSV | Available (see note) |
| Web UI on your home network (import, categorize, review, summary) | Available (see [Use it from other devices](#use-it-from-other-devices-home-wifi)) |
| Screenshots | Later |

> **Note on accuracy:** a small local model (`qwen2.5:7b`) is a helpful first guess, not a decision maker. In a first run on real data its confidence values were not well calibrated and its choices changed between two prompt versions for the same payments, so always review the sheet. A larger model (`TAXA_TEXT_MODEL=qwen2.5:14b`) is worth trying if your RAM allows.

Spec-driven and test-first: [`specs/`](specs/) is the source of truth.

## Privacy

- Everything runs on your machine; nothing is sent anywhere.
- Statements and results live in `~/.german-tax-consultant` (directories `0700`, files `0600`).
- The LLM step talks only to a local [Ollama](https://ollama.com). A non-loopback `TAXA_OLLAMA_URL` is refused unless you set `TAXA_ALLOW_REMOTE_LLM=1`. IBANs are masked and transaction ids are never sent in prompts.
- Never commit your own statements: `*.csv`, `*.pdf` and images are git-ignored outside `tests/fixtures/`, and all fixtures are synthetic.

## Setup

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 and the dependencies for you). Categorization additionally needs [Ollama](https://ollama.com).

```sh
brew install uv
git clone <this repo> && cd german-tax-consultant
uv sync
uv run taxa --help

# only for `taxa categorize`:
brew install ollama
ollama serve &                 # or start the Ollama app
ollama pull qwen2.5:7b
```

## Quick start

Two ways to run it; both use the same data (`~/.german-tax-consultant`).

**Web page** (easiest, also for other people on your home wifi):

```sh
ollama serve &                        # skip if the Ollama app is already running (needed for PDFs and categorizing)
uv run taxa serve                     # this computer only: http://127.0.0.1:8000
uv run taxa serve --host 0.0.0.0      # from your wifi: http://<this-computer's-ip>:8000 (see "Use it from other devices")
```

Open the address in a browser: **Import** (upload CSV/PDF) → **Categorize & review** → **Summary** (download CSV). Stop with Ctrl+C. `make serve` is a shortcut for the first variant.

**Terminal:**

```sh
uv run taxa import ~/Downloads/umsaetze-2025.csv
uv run taxa categorize --year 2025    # needs Ollama
uv run taxa summarize --year 2025
```

`uv run taxa --help` lists all commands.

## How to

### Import a bank statement
Export your account statement (or credit-card statement) as CSV from your bank's online banking, then:

```sh
uv run taxa import ~/Downloads/umsaetze-2025.csv
# OK    umsaetze-2025.csv: archived, 5 new, 0 duplicate
# Total: 5 new, 0 duplicate, 0 file(s) failed.
```

- Several files at once: `uv run taxa import jan.csv feb.csv mar.csv`.
- The original is copied into the archive (content-addressed, so the same file is stored only once).
- Re-importing a file, or importing overlapping statements, never creates duplicate transactions.
- A file that fails does not stop the others; the exit code is `1` if any file failed.
- Output shows file names and counts only, never payees, reasons or amounts.

### Import a PDF (receipt, invoice, payment notice)
```sh
uv run taxa import ~/Downloads/zahlungsavis.pdf     # needs Ollama running, see Setup
# OK    zahlungsavis.pdf: archived, 1 new, 0 duplicate
```

- Works for PDFs **with a text layer** that describe a payment; a document with several payments yields several transactions. Scanned PDFs (images) are not supported yet and fail with a clear message.
- The text is extracted locally and structured by your local Ollama model. IBANs are masked before the text is sent to the model and again in its answer.
- The model picks the payment/due/execution date when a document has several dates, and uses a negative amount for money paid out. **Check the date and amount of PDF imports in the summary**; the model can get them wrong.
- Re-importing the same PDF does not call the model again and never creates duplicates.

### List archived statements
```sh
uv run taxa docs
```

### Create the summary CSV
```sh
uv run taxa summarize --year 2025                 # -> ~/.german-tax-consultant/exports/summary-2025.csv
uv run taxa summarize -o ~/Desktop/summary.csv    # all years, custom location
```

Columns: `payee;date;amount;reason;currency;source;id`.
Dates are `dd.mm.yyyy` and amounts use a decimal comma (`-1234,50`), UTF-8 with BOM and `;` as delimiter, so German Excel/Numbers open it correctly. Negative amounts are money out.

### Categorize payments (local LLM)
Assigns each payment to a position of the tax return (see `uv run taxa catalog`) and writes a review sheet:

```sh
uv run taxa categorize --year 2025            # -> ~/.german-tax-consultant/exports/categorized-2025.csv
```

1. **Open the sheet** in Excel/Numbers. Columns: `payee;date;amount;reason;category_id;category_name;llm_reason;confidence;status;user_category_id;id`.
2. **Review.** `llm_reason` explains the proposal. Rows with `status` `needs_review` (low confidence or invalid model answer) need your attention first. Payments that are not tax relevant get category `0` (Nicht steuerrelevant).
3. **Correct** by typing the right category id into `user_category_id` (look up ids with `uv run taxa catalog`). Typing the id that is already proposed, or setting `status` to `confirmed`, confirms the row. Leave everything else empty.
4. **Save as CSV** (UTF-8 or the default German Excel CSV both work) and apply:
   ```sh
   uv run taxa review-import ~/.german-tax-consultant/exports/categorized-2025.csv
   # Review: 3 updated, 0 unchanged
   ```
5. **Repeat anytime.** Confirmed or edited rows are never changed by later runs. New payments are classified on the next `categorize`; `--all` also re-classifies rows that are only `proposed` (for example after switching the model).
6. `uv run taxa review-export --year 2025` writes the current state of the sheet without calling the LLM.

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `TAXA_OLLAMA_URL` | `http://localhost:11434` | Ollama endpoint (must be local) |
| `TAXA_TEXT_MODEL` | `qwen2.5:7b` | Model used for categorization; larger models (e.g. `qwen2.5:14b`) are more accurate |
| `TAXA_ALLOW_REMOTE_LLM` | off | `1` allows a non-local endpoint (your statements then leave this machine) |
| `TAXA_LOG_LEVEL` | `WARNING` (CLI), `INFO` (`taxa serve`) | `DEBUG`, `INFO`, `WARNING` or `ERROR`; see [Logging](#logging) |

#### Customize the catalog
The shipped catalog follows the numbered list of tax-return positions
([`catalog.yaml`](src/taxa/adapters/driven/catalog/catalog.yaml)). To change it, copy that file to
`~/.german-tax-consultant/catalog.yaml` and edit it: set `payment_relevant: true/false`, adjust `direction`
and add German keywords to `hint` to steer the model. Headings and document-only entries (Ident-Nr.,
Bescheinigungen, signature) are kept in the file but are not offered to the model.

### Use it from other devices (home wifi)
A small web page covers the whole flow in the browser: upload statements, categorize with progress, correct categories in a table, view and download the summary.

```sh
uv run taxa serve                    # only this computer: http://127.0.0.1:8000
uv run taxa serve --host 0.0.0.0     # reachable from your wifi: http://<this-computer's-ip>:8000
```

- Find the address with `ipconfig getifaddr en0` (macOS); `http://<computer-name>.local:8000` often works too.
- **There is no login.** Anyone on the same network can read your payments and change categories while the server runs. Use it only on a trusted home network (not guest wifi, not the internet) and stop it with Ctrl+C when done.
- The data is the same as the CLI's (`TAXA_DATA_DIR`). Ollama stays on this computer; other devices only talk to the web page.
- One change at a time: while a categorization runs, imports and edits wait ("busy").
- The page and the terminal never log statement content; the access log is off.

### Logging
Logs are printed in the terminal where you run the command (stderr); there is no log file. For `taxa serve` they appear live in that terminal; CLI commands only print warnings and errors unless you raise the level. Format: `<time> <LEVEL> <logger>: <message>`. Set the level with `TAXA_LOG_LEVEL`:

```sh
TAXA_LOG_LEVEL=info uv run taxa import statement.csv       # key events: counts per import / categorize / review
TAXA_LOG_LEVEL=debug uv run taxa categorize                # + per-batch progress, LLM call timings
TAXA_LOG_LEVEL=debug uv run taxa serve                     # + one line per web request
uv run taxa serve 2> taxa.log                              # keep the log in a file
```

`taxa serve` logs at `INFO` by default, one line per request such as `GET /summary -> 200 (4 ms)`. Logs never contain statement content (payees, amounts, reasons, IBANs, file names, prompts, model answers, transaction ids), not even at `DEBUG`: only counts, durations, status codes and error types.

### Use a different data directory
```sh
TAXA_DATA_DIR=~/tax-2025 uv run taxa import statement.csv
```

### Supported CSV formats
The parser detects encoding (UTF-8, UTF-8 BOM, Windows-1252), the delimiter (`;`, `,`, tab) and the header row, and skips lines before it. Recognized columns include:

| Meaning | Header names (case/umlaut-insensitive) |
|---|---|
| Booking date | `Buchungstag`, `Buchungsdatum`, `Buchung` (falls back to `Valuta`, `Wertstellung`) |
| Amount | `Betrag`, `Betrag (€)`, or separate `Soll` / `Haben` |
| Reason | `Verwendungszweck` (falls back to `Buchungstext`) |
| Payee | `Beguenstigter/Zahlungspflichtiger`, `Auftraggeber/Empfänger`, `Zahlungsempfänger*in`, `Zahlungspflichtige*r`, … |
| Currency | `Währung` (default `EUR`) |

Amounts must be in German notation (`1.234,56`). CSVs with a decimal point (e.g. `-12.30`) are not supported yet. If your bank's file is rejected, the error names the expected columns; adding a format is a small change in `csv_bank_parser.py` plus a test.

### Troubleshooting
| Message | Meaning |
|---|---|
| `no parser supports <file>` | Only `.csv` and `.pdf` are supported. |
| `has no text layer (scanned PDFs ...)` | The PDF is an image. Use the bank's CSV export or a text PDF. |
| `is not a readable PDF` | The file is damaged or encrypted. |
| `could not read payment data from the document` | The model did not return a usable payment (twice). Try a larger model or enter/import the payment from a CSV. |
| `no header row found` | The file has no recognizable date and amount columns. |
| `line N: not a German amount` | A row has a malformed amount; fix or remove that row. |
| `file not found or unreadable` | Check the path and permissions. |
| `cannot reach Ollama ... ollama serve` | Ollama is not running. Start it, then rerun `taxa categorize`. |
| `model not found; run: ollama pull ...` | Pull the model named in the message or change `TAXA_TEXT_MODEL`. |
| `refusing non-local LLM host` | `TAXA_OLLAMA_URL` points to another machine; use a local endpoint. |
| `... need review` after `categorize` | The model answered invalidly or with low confidence; review those rows in the sheet. |

## Development

```sh
make check      # ruff, mypy --strict, import-linter, pytest + coverage, spec traceability
make fmt        # auto-format and fix lint
uv run pytest tests/domain -q    # run a subset
```

How we work:
1. **Spec first**: add or change acceptance criteria (`AC-NN.M`) in `specs/`.
2. **Test next**: write a failing test whose name contains the criterion id (`test_ac04_7_...`).
3. **Then code**, then refactor. `scripts/check_traceability.py` fails if a criterion has no test.

Architecture is hexagonal and enforced by `import-linter`:

```
adapters (CLI, filesystem, CSV, ...)  ->  application (use cases, ports)  ->  domain (pure)
```

New bank format, input type, LLM provider or UI = a new adapter wired in `src/taxa/bootstrap.py`; the core stays untouched. See [`specs/08-architecture.md`](specs/08-architecture.md).

```
src/taxa/
  domain/        entities and pure parsing (stdlib only)
  application/   use cases + ports (Protocols) + DTOs
  adapters/      driving/cli, driven/{storage,parsing,export}
  bootstrap.py   composition root
  main.py        entry point
specs/           acceptance criteria
tests/           domain, application, adapters, contract, e2e, architecture, fixtures (synthetic)
```

## License
MIT, see [`LICENSE`](LICENSE).
