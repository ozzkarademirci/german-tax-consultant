# 06 – Categorization

A `Categorization` links one transaction to one catalog entry, with the reason (why), a confidence, a status and a source.

## Statuses and sources
- Status: `proposed` (LLM or rule suggestion), `needs_review` (LLM output invalid/low confidence), `confirmed` (user accepted), `edited` (user changed the category).
- Source: `llm`, `rule`, `user`.
- `confirmed` and `edited` are **locked**: automatic re-categorization never overwrites them.

## Acceptance criteria (entity)
- AC-06.1 Confidence must be within `0.0..1.0`; otherwise `ValueError`.
- AC-06.2 `edit(category_id)` returns a copy with the new category, status `edited`, source `user`, confidence `1.0`.
- AC-06.3 `confirm()` returns a copy keeping the category, with status `confirmed`.
- AC-06.4 `is_locked` is true exactly for `confirmed` and `edited`.

## Use case: `CategorizeTransactions`
Classifies transactions in batches with the `LLM` port, validates every answer, persists categorizations through the `CategorizationRepository` after each batch.

Which transactions are classified: those without a categorization, those with status `needs_review`, and (only with `recategorize=True`) those with status `proposed`. `confirmed`/`edited` are never touched.

- AC-06.5 The system prompt lists every assignable category (id, name, direction, hint) and no non-relevant one, and tells the model to answer only with JSON; the response schema restricts `category_id` to the assignable ids and `ref` to the references of the batch (`T1..Tn`). References are deliberately not plain integers so a small model cannot confuse them with category ids.
- AC-06.6 The user prompt labels transactions `T1..Tn` and contains date, signed amount, payee and reason; it never contains transaction ids, and IBANs are masked as `[IBAN]`.
- AC-06.7 A valid answer becomes a `Categorization` with status `proposed`, source `llm`, the model's category, confidence and reason.
- AC-06.8 A confidence below 0.5 yields status `needs_review` with the suggested category kept.
- AC-06.9 An answer item is invalid if its `ref` is missing, not of the form `T<n>`, out of range or duplicated, its category id is not assignable, its confidence is outside 0..1, or the reason is not a string; missing items count as invalid. Invalid items are re-asked once (only those); if still invalid they become category 0, confidence 0, status `needs_review`, with a reason saying the automatic classification failed.
- AC-06.10 An LLM answer that is not valid JSON counts as invalid for the whole batch (retry once, then fallback). `LLMUnavailable` aborts the run and propagates; results of earlier batches stay saved.
- AC-06.11 At most `batch_size` (default 10) transactions are sent per call.
- AC-06.12 `confirmed` and `edited` categorizations are neither sent to the LLM nor overwritten.
- AC-06.13 `proposed` categorizations are kept unless `recategorize=True`; `needs_review` and uncategorized ones are classified.
- AC-06.14 The result reports `categorized` (classified in this run, including needs_review), `needs_review` and `skipped` counts; with nothing to do the LLM is not called.
- AC-06.15 `on_progress(done, total)` is called after each batch.
- AC-06.16 `year` limits the run to transactions booked in that year.
- AC-06.20 The retry prompt differs from the first one: it adds a note that the previous answer was invalid and restates how to use `ref` and `category_id` (an identical prompt at temperature 0 would repeat the same mistake).
- AC-06.17 [planned] User corrections are learned as payee rules and applied before the LLM.

## Port: `CategorizationRepository` (contract, all implementations)
- AC-06.18 `save_many` upserts by transaction id; `get` returns the saved item or `None`; `find_all` returns all items.
- AC-06.19 The JSON implementation persists across instances, writes with mode `0600`, and raises `StorageCorrupt` for a corrupt file.
