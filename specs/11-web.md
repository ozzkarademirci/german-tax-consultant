# 11 – Web adapter (home network)

A thin driving adapter (FastAPI + HTMX, server-rendered) so a second person on the home network can use `taxa` from a browser. Same rule as the CLI: request → DTO → one use case → render. No business logic.

> **Trust model.** There is no authentication (spec 00 non-goal). Anyone who can reach the port can read payees and amounts and change categorizations. The server therefore binds to loopback by default; exposing it on the LAN is an explicit opt-in for a trusted home network. Do not expose it to the internet.

## Pages
| Route | Use case |
|---|---|
| `GET /` | `ListDocuments` (+ upload form) |
| `POST /import` | `ImportStatements` |
| `GET /review?year=` | `ListReviewRows`, `ListCatalog` (+ categorize panel) |
| `POST /categorize` | `CategorizeTransactions` (background job) |
| `GET /categorize/status` | job state |
| `POST /review/{id}` | `ReviewCategorization` |
| `GET /summary?year=` | `BuildSummary` |
| `GET /summary.csv?year=` | `ExportSummary` |

## Acceptance criteria
- AC-11.1 `GET /` renders the archived documents (newest first, an empty archive shows a hint) and the "not tax advice" disclaimer.
- AC-11.2 `POST /import` imports each uploaded `.csv`/`.pdf` through `ImportStatements` and shows one line per file (name and counts only); a failing file does not stop the others; any other extension is reported as failed without calling the use case.
- AC-11.3 Uploaded bytes are written to a private temporary directory (mode `0700`, files `0600`) and removed after the import, also when it fails; the client-supplied filename is reduced to its base name.
- AC-11.4 An upload larger than the limit (25 MB) is reported as a failed file and is not imported.
- AC-11.5 `POST /categorize` starts one background job running `CategorizeTransactions` (optional year and `recategorize`); `GET /categorize/status` reports idle, running (done/total), finished (counts) or failed (error message without traceback).
- AC-11.6 Write operations are serialized: while a categorize job runs, a second categorize, an import or a review edit is refused with status 409 and a "busy" message.
- AC-11.7 `GET /review` lists one row per transaction (payee, date, amount, reason, category, status, LLM reason) with a category selector built from the catalog; `year` filters the rows; an empty list shows a hint.
- AC-11.8 `POST /review/{id}` with a category applies a `RowEdit` and returns the updated row (status `edited`, or `confirmed` for the same category); with `confirm=1` and no category it confirms the current one; use case errors are shown in the row.
- AC-11.9 `GET /summary` lists the payment list; `GET /summary.csv` returns the exact file `ExportSummary` writes, as an attachment.
- AC-11.10 All statement-derived text (payee, reason, file names, messages) is HTML-escaped.
- AC-11.11 Unexpected domain errors are rendered as their message only; request bodies, statement content and tracebacks are never logged and the access log is disabled.
- AC-11.12 `taxa serve` binds `127.0.0.1:8000` by default; `--host` and `--port` override; a non-loopback host prints a warning that the page is unauthenticated.
- AC-11.14 Every request is logged at INFO as `<METHOD> <route template> -> <status> (<ms> ms)`: the route template (for example `/review/{transaction_id}`), never the real path parameters, query string, form data or uploaded content; busy refusals are logged at WARNING.
- AC-11.13 The web adapter depends only on the facade and DTOs (enforced by import-linter, spec 08) and is wired only in `main.py`.

## Non-goals
Authentication, TLS, CSRF protection, multi-user separation, and access from outside the home network.
