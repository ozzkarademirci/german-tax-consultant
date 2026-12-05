# 01 – Import and archive

`taxa import <file...>` parses each file into transactions, archives the original, and persists the transactions. Files are processed independently: one failure never aborts the batch.

## Flow per file
1. Select the first registered parser whose `supports(path)` is true (open/closed: new formats = new parser).
2. Parse into raw transactions (no persistence yet).
3. Archive the original (content-addressed by sha256).
4. Build `Transaction`s (with occurrence index to tell apart identical lines) and persist; count new vs duplicate.

Parsing happens **before** archiving, so a file that cannot be parsed is not archived and can simply be re-imported after the problem is fixed.

## Acceptance criteria – use cases
- AC-01.1 A supported file is parsed, archived and its transactions stored; the outcome reports the document id, `is_new_document=True`, the number of new transactions and zero duplicates.
- AC-01.2 Re-importing a file with identical content creates no second document (`is_new_document=False`) and stores no transactions (all counted as duplicates).
- AC-01.3 Identical lines within one statement (same date, amount, payee, reason) are all kept; their ids differ by occurrence index; re-import still stores nothing new.
- AC-01.4 A transaction contained in two overlapping statements is stored once.
- AC-01.5 A file no parser supports yields an error outcome (`UnsupportedFormat`), is not archived, and other files in the batch are still processed.
- AC-01.6 A parser that raises a domain error yields an error outcome; the file is not archived and nothing is persisted for it.
- AC-01.7 A missing file yields an error outcome (`DocumentNotFound`).
- AC-01.8 The first parser that supports the file is used; later parsers are not consulted for parsing.
- AC-01.9 `ListDocuments` returns all archived documents, newest first.

## Acceptance criteria – document store port (contract, all implementations)
- AC-01.10 `add(path)` stores the content; the document id is the sha256 hex digest of the content; `is_new=True`; the stored copy has identical bytes.
- AC-01.11 Adding identical content again, even under another file name, returns the existing document with `is_new=False`.
- AC-01.12 `get(id)` returns the stored document or `None`; `list_all()` returns newest first.

## Acceptance criteria – transaction repository port (contract, all implementations)
- AC-01.13 `add_many` returns the number of newly stored transactions and ignores ids that already exist.
- AC-01.14 `find(year)` returns only transactions booked in that year (all if `None`), ordered by booking date, ties in insertion order.

## Acceptance criteria – domain
- AC-01.15 `transactions_from_raw` assigns occurrence indexes per identical (date, amount, payee, reason) group in input order and sets the source document id.

## Acceptance criteria – filesystem document store
- AC-01.16 The data root is created with mode `0700`; archived files and the manifest have mode `0600`.
- AC-01.17 The archived copy lives at `<root>/documents/<year of import>/<sha256[:12]>-<safe name>`; unsafe characters in the name are replaced, path separators never survive.
- AC-01.18 The archive persists: a new store instance over the same root sees the documents archived earlier.
- AC-01.19 Adding a path that does not exist raises `DocumentNotFound`.

## Acceptance criteria – JSON transaction repository
- AC-01.20 Transactions persist across repository instances (amounts as exact decimal strings).
- AC-01.21 The transactions file has mode `0600`; writes are atomic (a crash never leaves a half-written file).
- AC-01.22 A corrupt transactions file raises `StorageCorrupt` instead of silently returning an empty list.

## Re-import without re-parsing
LLM-based parsers (PDF) may word the same document differently on each run, which would create a second transaction id. Therefore a file whose content is already archived and has stored transactions is not parsed again.

- AC-01.23 `DocumentStore.find_existing(path)` returns the archived document with identical content, or `None`; a missing file raises `DocumentNotFound` (contract, all implementations).
- AC-01.24 Re-importing a file that is already archived and has stored transactions does not call any parser; the outcome reports `is_new_document=False`, zero new and as duplicates the number of transactions stored for that document.
- AC-01.25 A file that is archived but has no stored transactions (e.g. a crash between archiving and saving) is parsed again.
