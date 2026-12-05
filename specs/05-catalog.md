# 05 – Catalog

The catalog is the numbered list of Steuererklärung positions a payment can belong to. It is data (YAML), user-editable, and loaded through the `CatalogProvider` port.

## Entry fields
`id` (int), `name`, `section`, `payment_relevant` (bool), `direction` (`expense` | `income` | `either`), `hint` (German keywords for the LLM prompt, optional).

Only `payment_relevant` entries can be assigned to a payment. Entries such as "Ident-Nr.", "Datum", "Unterschrift" stay in the file for completeness with `payment_relevant: false`.

## Acceptance criteria
- AC-05.1 Every catalog contains the synthetic entry `0 = Nicht steuerrelevant`, which is always assignable, even if the source list does not define it.
- AC-05.2 Duplicate ids are rejected with `InvalidCatalog`.
- AC-05.3 `assignable()` returns id 0 followed by all `payment_relevant` entries, ordered by id; non-relevant entries are excluded.
- AC-05.4 `get(id)` for an unknown id raises `UnknownCategory`.
- AC-05.5 The shipped `catalog.yaml` contains every id of the source list exactly once (2, 3, 4 and 13–57) and marks the payment-relevant ones; headings and document-only entries (Ident-Nr., Nachweise, Bescheinigungen, Bestätigung/Datum/Unterschrift) are not payment-relevant.
- AC-05.6 The YAML provider rejects malformed entries (missing `id`/`name`, bad `direction`) with `InvalidCatalog`.
- AC-05.7 A `catalog.yaml` in the data directory overrides the shipped catalog.
