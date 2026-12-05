# 02 – Bank CSV parsing

The CSV parser turns exported bank statements into raw transactions. It is format-tolerant (German banks differ) but deterministic: no LLM involved.

## Format tolerance
- Encoding: UTF-8 (with or without BOM), falling back to Windows-1252 / ISO-8859-1.
- Delimiter: `;`, `,` or tab, detected by finding a header row.
- Preamble: metadata lines before the header row are skipped.
- Header aliases (case, umlaut and punctuation insensitive): e.g. `Buchungstag`, `Buchungsdatum`, `Buchung`; `Betrag`, `Betrag (€)`; `Verwendungszweck`; `Begünstigter/Zahlungspflichtiger`, `Auftraggeber/Empfänger`, `Zahlungsempfänger*in`, `Zahlungspflichtige*r`; `Soll`/`Haben`; `Währung`.

## Acceptance criteria
- AC-02.1 `supports(path)` is true for `.csv` (any case) and false for other extensions.
- AC-02.2 UTF-8, UTF-8 with BOM and Windows-1252 files all decode correctly (umlauts and `ß` intact).
- AC-02.3 `;`, `,` and tab delimited files are parsed.
- AC-02.4 Lines before the header row are ignored; the header row is the first row containing a date column and an amount (or Soll/Haben) column.
- AC-02.5 Amounts are parsed as German decimals incl. thousands separators and signs; with separate `Soll`/`Haben` columns, Soll is negative and Haben positive.
- AC-02.6 Quoted multi-line `Verwendungszweck` values are preserved (whitespace squashed).
- AC-02.7 The booking date column (`Buchungstag`) wins over the value date (`Valuta`, `Wertstellung`); the value date is used only if there is no booking date column.
- AC-02.8 Blank rows and rows without any date are skipped.
- AC-02.9 A row with a date but an unparseable amount raises a domain error naming the line number; nothing is returned.
- AC-02.10 With separate payer/recipient columns, a negative amount uses the recipient, a positive amount uses the payer; with a single combined column it is used as is; the first non-empty candidate wins.
- AC-02.11 The reason falls back to `Buchungstext` when `Verwendungszweck` is empty or absent.
- AC-02.12 A `Währung` column sets the currency; default is `EUR`.
- AC-02.13 A file without a recognizable header raises `UnsupportedFormat` with a hint about the expected columns.
- AC-02.14 A missing file raises `DocumentNotFound`.
- AC-02.15 Row order of the file is preserved.
- AC-02.16 Credit-card exports (`Buchungsdatum`, `Buchungsbetrag`, `Buchungswährung`, `Transaktionsbeschreibung`, `Transaktionsbeschreibung Zusatz`) are supported: the amount is the booking amount in the account currency (never `Originalbetrag`), the payee is the transaction description, the reason is its additive text, and the card holder column (`Umsatz getätigt von`) is never used as payee.
