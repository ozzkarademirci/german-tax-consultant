"""Turns the text of a payment document into raw transactions with the LLM port."""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from taxa.application.ports.driven import LLM
from taxa.domain.errors import InvalidAmount, InvalidDate, InvalidLLMOutput
from taxa.domain.money import parse_german_amount, parse_german_date
from taxa.domain.privacy import mask_iban
from taxa.domain.transaction import RawTransaction

DEFAULT_MAX_CHARS = 12000
_MAX_FIELD = 300
_PLAIN_DECIMAL = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_CURRENCY = re.compile(r"^[A-Za-z]{3}$")

SYSTEM_PROMPT = """\
You extract payments from the text of a German bank document: a receipt, invoice, payment or \
direct-debit notice, or an account statement. Return every payment the document announces or \
confirms, as JSON matching the given schema.

Rules:
- date: format YYYY-MM-DD. Use the date the payment is, or was, executed or due (Fälligkeit, \
Zahlungsdatum, Buchungsdatum, Ausführungsdatum). If the document has several dates, prefer that \
one over the date the document was created.
- amount: a plain decimal number with "." as decimal separator, no thousands separator, no \
currency symbol. Use a negative number for money paid out of the account holder's account \
(purchase, invoice, direct debit) and a positive number for money received.
- currency: ISO code such as EUR.
- payee: the other party (merchant, creditor, sender), not the account holder.
- reason: the purpose or reference in a few words (invoice or contract number, period). \
Never include IBANs.
- Use only what is in the text; never invent values.
- Answer ONLY with JSON.
"""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "transactions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string"},
                    "amount": {"type": "string"},
                    "currency": {"type": "string"},
                    "payee": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["date", "amount", "payee"],
            },
        }
    },
    "required": ["transactions"],
}

FAILURE_MESSAGE = "could not read payment data from the document"


def _clean(text: str) -> str:
    return mask_iban(" ".join(text.split()))[:_MAX_FIELD]


def _parse_amount(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, int | float):
            amount = Decimal(str(value))
        elif isinstance(value, str):
            text = value.strip()
            amount = Decimal(text) if _PLAIN_DECIMAL.match(text) else parse_german_amount(text)
        else:
            return None
    except (InvalidOperation, InvalidAmount):
        return None
    return amount if amount.is_finite() else None


def _to_raw(item: Any) -> RawTransaction | None:
    if not isinstance(item, dict):
        return None
    raw_date, payee, reason = item.get("date"), item.get("payee"), item.get("reason", "")
    if not isinstance(raw_date, str) or not isinstance(payee, str):
        return None
    if reason is None:
        reason = ""
    if not isinstance(reason, str):
        return None
    amount = _parse_amount(item.get("amount"))
    if amount is None:
        return None
    try:
        booking_date = parse_german_date(raw_date)
    except InvalidDate:
        return None
    currency = item.get("currency")
    return RawTransaction(
        booking_date=booking_date,
        amount=amount,
        payee=_clean(payee),
        reason=_clean(reason),
        currency=currency.upper()
        if isinstance(currency, str) and _CURRENCY.match(currency)
        else "EUR",
    )


class LlmTransactionExtractor:
    """Messages never include document content. `LLMUnavailable` propagates."""

    def __init__(self, llm: LLM, max_chars: int = DEFAULT_MAX_CHARS) -> None:
        self._llm = llm
        self._max_chars = max_chars

    def extract(self, pages: Sequence[str]) -> list[RawTransaction]:
        chunks = self._chunks(pages)
        results: list[RawTransaction] = []
        for chunk in chunks:
            results.extend(self._extract_chunk(chunk, require_items=len(chunks) == 1))
        if not results:
            raise InvalidLLMOutput(FAILURE_MESSAGE)
        return results

    def _chunks(self, pages: Sequence[str]) -> list[str]:
        chunks: list[str] = []
        current = ""
        for page in pages:
            text = page.strip()[: self._max_chars]
            if not text:
                continue
            if current and len(current) + 2 + len(text) > self._max_chars:
                chunks.append(current)
                current = text
            else:
                current = f"{current}\n\n{text}" if current else text
        if current:
            chunks.append(current)
        return chunks

    def _extract_chunk(self, text: str, *, require_items: bool) -> list[RawTransaction]:
        for _attempt in range(2):
            parsed = self._ask(text)
            if parsed is not None and (parsed or not require_items):
                return parsed
        raise InvalidLLMOutput(FAILURE_MESSAGE)

    def _ask(self, text: str) -> list[RawTransaction] | None:
        """None = unusable answer."""
        try:
            raw = self._llm.generate_json(
                system=SYSTEM_PROMPT, prompt=f"Document text:\n{mask_iban(text)}", schema=SCHEMA
            )
        except InvalidLLMOutput:
            return None
        items = raw.get("transactions")
        if not isinstance(items, list):
            return None
        converted = [_to_raw(item) for item in items]
        if any(item is None for item in converted):
            return None
        return [item for item in converted if item is not None]
