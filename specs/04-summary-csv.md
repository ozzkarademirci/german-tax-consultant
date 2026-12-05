# 04 – Summary

The summary is the normalized payment list: `payee;date;amount;reason` (plus `id` and `source` for traceability).

## Acceptance criteria – use cases
- AC-04.1 `BuildSummary` returns one row per stored transaction with payee, booking date, signed amount, currency, reason, transaction id and the source document's original file name, ordered by booking date.
- AC-04.2 With `year=2025`, only transactions booked in 2025 are returned.
- AC-04.3 Without a year, all transactions are returned.
- AC-04.4 If a transaction's source document is unknown, the source is shown as an empty string (the summary never fails because of a missing document).
- AC-04.5 `ExportSummary` writes the rows of `BuildSummary` through the `SummaryExporter` port to the requested destination and returns the row count.

## Acceptance criteria – CSV exporter adapter
(added with the adapter)

- AC-04.6 The CSV header is `payee;date;amount;reason;currency;source;id`.
- AC-04.7 Dates are written as `dd.mm.yyyy` and amounts with a decimal comma and no thousands separator (`-1234,50`), so German Excel opens them correctly.
- AC-04.8 The file is UTF-8 with BOM, delimiter `;`, and cells containing `;`, `"` or line breaks are quoted.
- AC-04.9 Text cells starting with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'` (formula-injection guard); the amount column is never altered.
- AC-04.10 The exported file has mode `0600`; parent directories are created if missing.
