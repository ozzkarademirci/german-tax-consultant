# 00 – Overview

## Purpose
`taxa` helps a taxpayer in Germany prepare the Steuererklärung: it ingests bank statements, archives the originals, produces a normalized list of payments, and (iteration 2) proposes a tax-return category for each payment using a **local** LLM. The user always has the last word.

> Organizational aid only. Not tax advice. Verify with a Steuerberater / ELSTER.

## Scope (v1)
- Inputs: bank statement/credit-card **CSV** and text-based **PDF** documents that describe payments (single-payment documents are the main case). Screenshots and scanned PDFs are out of scope (v2).
- Local archive of every imported original.
- Summary CSV: `payee;date;amount;reason`.
- Categorization against the catalog (spec 05) with LLM reason; user corrections persist.
- Terminal CLI and a local web adapter for the home network (spec 11). The core must be UI-agnostic (see spec 08).

## Non-goals (v1)
- Submitting anything to ELSTER, computing tax, or giving tax advice.
- Cloud processing. No statement content leaves the machine.
- Multi-user, authentication, sync. (The web adapter is unauthenticated and meant for a trusted home network only, see spec 11.)

## Glossary
| Term | Meaning |
|---|---|
| Statement | An imported bank document (CSV or PDF). |
| Transaction | One payment line: payee, booking date, amount (signed `Decimal`), currency, reason. |
| Catalog | The numbered list of tax-return positions a payment can belong to. |
| Categorization | The assignment of a transaction to a catalog entry, with reason, confidence, status, source. |
| Status | `proposed` (LLM/rule), `needs_review`, `confirmed` (user accepted), `edited` (user changed). |
| Data dir | `~/.german-tax-consultant` (overridable by config/env). |

## Data model
- `Transaction(id, payee, booking_date, amount, currency, reason, source_doc_id)`; `amount < 0` = money out.
- `id = sha256(booking_date | amount | payee | reason | occurrence_index)`; `occurrence_index` distinguishes identical lines within one document.
- `Categorization(transaction_id, category_id, reason, confidence, status, source)`; `source ∈ {llm, rule, user}`.

## Cross-cutting acceptance criteria
- AC-00.1 Money is represented as `Decimal`, never `float`.
- AC-00.2 Re-importing the same file produces no duplicate documents or transactions.
- AC-00.3 The data directory is created with mode `0700`, stored files `0600`.
- AC-00.4 Statement content is never written to logs.
- AC-00.5 The LLM endpoint must be loopback unless the user explicitly opts in.
- AC-00.6 German amounts parse exactly: `1.234,56` → `Decimal("1234.56")`; `-12,30`, `12,30-` and `12,30 S` are negative; `+5,00`, `5,00 H` and `5,00 EUR` are positive; invalid input raises `InvalidAmount`.
- AC-00.7 Dates parse from `dd.mm.yyyy`, `dd.mm.yy` (20yy) and ISO `yyyy-mm-dd`; invalid input raises `InvalidDate`.
- AC-00.8 The transaction id is deterministic, depends on date, amount, payee, reason and occurrence index, and differs when any of them differs; whitespace-only differences in payee/reason do not change it.
- AC-00.9 A `Transaction` is immutable and rejects a non-`Decimal` amount.
- AC-00.10 Logging follows the standard library conventions: every module that logs uses `logging.getLogger(__name__)` (so all loggers live under `taxa`), messages use lazy `%s` arguments, and library code never configures logging (no `basicConfig`, handlers or levels); only `taxa/logging_config.py`, called from `main.py`, does.
- AC-00.11 Logs never contain statement content: no payees, reasons, amounts, IBANs, file names, prompts, model answers or transaction ids, not even at DEBUG. They carry counts, short document ids, file suffixes, HTTP status codes, durations and exception class names only.
- AC-00.12 The level comes from `TAXA_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`, case-insensitive; an unknown value falls back to the default). Default: `WARNING` for CLI commands, `INFO` for `taxa serve`. Output goes to stderr as `<ISO time> <LEVEL> <logger>: <message>`; configuring twice never duplicates output.
- AC-00.13 Key events are logged at INFO: import started/finished (counts), categorization started/finished (counts), review applied (counts). Per-file results, per-batch progress and LLM call timings are logged at DEBUG; failures (a file that cannot be imported, an unreachable or invalid LLM, rows the model could not classify) at WARNING or ERROR.
