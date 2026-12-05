"""Builds the LLM prompts and the response schema for categorization (pure functions)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from taxa.domain.catalog import Catalog
from taxa.domain.privacy import mask_iban
from taxa.domain.transaction import Transaction

_MAX_FIELD = 300

SYSTEM_TEMPLATE = """\
You assign German bank transactions to positions of the German income tax return \
(Steuererklärung). Each transaction has a reference like T1, T2, ... For each transaction choose \
exactly ONE category id from the category list below.

Rules:
- Negative amounts are payments made, positive amounts are money received.
- Choose 0 (Nicht steuerrelevant) when the transaction is not clearly tax relevant \
(groceries, restaurants, private shopping, rent of the own flat, transfers between own accounts).
- Respect the direction of a category (expense = money out, income = money in).
- "confidence" is your certainty between 0 and 1; use a low value when unsure.
- "reason" is ONE short sentence in German explaining the choice; never repeat personal data.
- "ref" is the transaction reference exactly as given (T1, T2, ...). It is NOT a category id. \
"category_id" must come ONLY from the category list below.
- Answer ONLY with JSON matching the given schema. Include every transaction reference exactly once.

Categories (id | name | direction | keywords):
{categories}
"""


def build_system_prompt(catalog: Catalog) -> str:
    lines = []
    for category in catalog.assignable():
        hint = category.hint.strip() or "-"
        lines.append(f"{category.id} | {category.name} | {category.direction.value} | {hint}")
    return SYSTEM_TEMPLATE.format(categories="\n".join(lines))


def _field(text: str) -> str:
    return mask_iban(" ".join(text.split()))[:_MAX_FIELD].replace("|", "/")


RETRY_NOTE = (
    "Note: your previous answer was invalid. Use exactly the references T1, T2, ... shown above "
    'as "ref" (a reference is NOT a category id) and take "category_id" only from the category '
    "list. Answer with JSON only."
)


def build_user_prompt(transactions: Sequence[Transaction]) -> str:
    """Referenced lines only (T1..Tn); transaction ids never leave the application."""
    lines = [
        f"T{number} | {tx.booking_date.isoformat()} | {format(tx.amount, 'f')} {tx.currency} "
        f"| {_field(tx.payee)} | {_field(tx.reason)}"
        for number, tx in enumerate(transactions, start=1)
    ]
    return "Transactions (ref | date | amount | payee | reason):\n" + "\n".join(lines)


def response_schema(catalog: Catalog, count: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "ref": {"type": "string", "enum": [f"T{n}" for n in range(1, count + 1)]},
                        "category_id": {
                            "type": "integer",
                            "enum": [c.id for c in catalog.assignable()],
                        },
                        "confidence": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["ref", "category_id", "confidence", "reason"],
                },
            }
        },
        "required": ["results"],
    }
