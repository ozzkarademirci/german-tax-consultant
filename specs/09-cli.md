# 09 – CLI adapter

The CLI is a thin driving adapter: parse arguments → build a request DTO → call one use case → print. No business logic.

## Commands (v1)
| Command | Use case |
|---|---|
| `taxa import <file...>` | `ImportStatements` |
| `taxa docs` | `ListDocuments` |
| `taxa summarize [--year Y] [-o FILE]` | `ExportSummary` |

## Acceptance criteria
- AC-09.1 `import` prints one line per file (name and counts only, never statement content) and a total; exit code 0 if every file succeeded, 1 if any failed (the others are still imported).
- AC-09.2 `import` without files is a usage error (exit code 2).
- AC-09.3 `docs` lists archived documents (short id, import time, size, name), newest first; an empty archive prints a hint.
- AC-09.4 `summarize -o FILE` writes the summary CSV to FILE and prints the row count; without `-o` the file goes to `<data dir>/exports/summary-<year|all>.csv`.
- AC-09.5 `summarize --year 2025` only includes transactions booked in 2025.
- AC-09.6 `--help` of the root command states that the tool is an organizational aid and not tax advice.
- AC-09.7 The data directory is `$TAXA_DATA_DIR` if set, otherwise `~/.german-tax-consultant`.
- AC-09.8 End to end: importing a bank CSV and summarizing it produces the expected CSV; importing the same file again changes nothing (see AC-00.2).

## Categorization commands
| Command | Use case |
|---|---|
| `taxa categorize [--year Y] [--all] [-o FILE]` | `CategorizeTransactions`, then `ExportReviewSheet` |
| `taxa review-export [--year Y] [-o FILE]` | `ExportReviewSheet` (no LLM call) |
| `taxa review-import FILE` | `ImportReviewSheet` |
| `taxa catalog` | `ListCatalog` |

- AC-09.9 `categorize` classifies, prints counts (categorized, needs review, skipped) and writes the review sheet to `-o` or `<data dir>/exports/categorized-<year|all>.csv`; `--all` also re-classifies `proposed` rows.
- AC-09.10 If the LLM is unavailable, `categorize` prints the error without a traceback and exits with 1.
- AC-09.11 `review-export` writes the sheet without calling the LLM.
- AC-09.12 `review-import FILE` applies the edits and prints `updated`, `unchanged` and errors; exit code 1 if there were errors.
- AC-09.13 `catalog` lists the assignable categories (id, name, direction).
- AC-09.14 Settings: `TAXA_OLLAMA_URL` (default `http://localhost:11434`), `TAXA_TEXT_MODEL` (default `qwen2.5:7b`), `TAXA_ALLOW_REMOTE_LLM` (`1`/`true` to allow a non-loopback LLM).
- AC-09.15 `TAXA_LOG_LEVEL` sets the log level (spec 00, AC-00.12); logs go to stderr, command output stays on stdout.
