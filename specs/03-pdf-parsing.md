# 03 – PDF parsing (single-payment documents)

v1 targets PDFs with a text layer that describe **one payment** (receipt, invoice, direct-debit or payment notice); statements with several lines also work because the extractor returns 0..n transactions. The text is extracted with `pdfplumber` and structured by the local LLM. Scanned PDFs (no text layer) are not supported in v1.

Privacy: IBANs are masked before the text is sent to the model and again in the model's output.

## Text extraction
- AC-03.1 `supports(path)` is true for `.pdf` (any case) and false for other extensions.
- AC-03.2 The text of every page is extracted; a PDF without any extractable text raises `NoTextLayer` with a hint that scanned PDFs are not supported yet.
- AC-03.3 A file that is not a readable PDF raises `UnsupportedFormat`; a missing file raises `DocumentNotFound`.

## LLM extraction
- AC-03.4 The prompt contains the document text with IBANs masked as `[IBAN]`; the system prompt defines the JSON schema and the rules (ISO date; plain decimal amount with `.`; negative = money paid out, positive = money received; the payment/due/execution date wins over a document creation date; payee = the other party, not the account holder).
- AC-03.5 A valid answer becomes `RawTransaction`s: ISO or `dd.mm.yyyy` dates, plain decimal amounts (`-12.34`; German notation is also accepted), a 3-letter currency (default `EUR`), payee and reason with whitespace squashed.
- AC-03.6 An invalid answer (missing/invalid fields, wrong shape, or no transaction at all) is re-asked once with the same input; if it is still invalid the import fails with `InvalidLLMOutput` and a message that contains no document content.
- AC-03.7 `LLMUnavailable` propagates unchanged.
- AC-03.8 IBANs that the model repeats in payee or reason are masked in the result.
- AC-03.9 Pages are sent together up to a size limit; larger documents are split by whole pages into several calls and the results are concatenated; a single page above the limit is truncated.
- AC-03.10 The composed `PdfStatementParser` turns a real PDF file into transactions end to end (text extraction + LLM) and is registered after the CSV parser in the composition root.
