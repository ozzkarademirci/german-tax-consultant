# 07 – Review loop

The LLM only proposes. The user reviews the categorized list (a CSV sheet in v1, a UI later), corrects what is wrong (typically "Nicht steuerrelevant" vs. relevant) and confirms. Reviewed rows survive every later categorization run.

## Sheet columns
`payee;date;amount;reason;category_id;category_name;llm_reason;confidence;status;user_category_id;id`

The user edits only `user_category_id` (and may set `status` to `confirmed`). `id` is written as `tx-<hash>` so spreadsheets never turn it into a number.

## Use case: `ReviewCategorization`
- AC-07.1 A row edit with a category id different from the current one stores status `edited`, source `user`, confidence 1.0; if the transaction had no categorization yet, one is created.
- AC-07.2 A row edit with the same category id, or with `confirm=True` and no category, stores status `confirmed` and keeps the category.
- AC-07.3 An unknown transaction id is reported as an error; the other edits are still applied.
- AC-07.4 A category id that is not in the catalog is reported as an error; the other edits are still applied.
- AC-07.5 Reviewed rows are not changed by a later `categorize` run (end to end).

## Use case: `ExportReviewSheet`
- AC-07.6 One row per transaction (optionally of one year) in booking-date order with payee, date, amount, reason and the current categorization (category id and name, LLM reason, confidence, status); transactions without categorization have empty category fields and status `uncategorized`.

## Use case: `ListReviewRows`
- AC-07.12 Returns the same rows (same order and content) that `ExportReviewSheet` writes, as data, for adapters that render the list themselves (web UI); optionally for one year.
- AC-07.13 Without transactions it returns no rows.

## Adapter: CSV review sheet
- AC-07.7 Writes UTF-8 with BOM, delimiter `;`, German dates/amounts/confidence (`0,85`), `tx-` prefixed ids, formula-injection guard on text cells, file mode `0600`.
- AC-07.8 Reading: a non-empty `user_category_id` differing from `category_id` is an edit; equal is a confirmation; empty with `status` = `confirmed` is a confirmation; anything else yields no edit.
- AC-07.9 Reading tolerates UTF-8 with/without BOM and Windows-1252, and `;` or `,` as delimiter (spreadsheet re-saves), and ids with or without the `tx-` prefix.
- AC-07.10 A non-integer `user_category_id` or an unknown header is reported as an error for that row/file; valid rows are still returned.

## Use case: `ImportReviewSheet`
- AC-07.11 Reads the sheet and applies its edits through `ReviewCategorization`; reports `updated`, `unchanged` and error messages (sheet errors included).
