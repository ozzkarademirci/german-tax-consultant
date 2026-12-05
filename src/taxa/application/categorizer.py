"""Asks the LLM about a batch of transactions and validates every answer item."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from taxa.application.ports.driven import LLM
from taxa.application.prompting import (
    RETRY_NOTE,
    build_system_prompt,
    build_user_prompt,
    response_schema,
)
from taxa.domain.catalog import Catalog
from taxa.domain.errors import InvalidLLMOutput
from taxa.domain.transaction import Transaction

_MAX_REASON = 300
_REF = re.compile(r"^T([1-9]\d*)$")


@dataclass(frozen=True, slots=True)
class Classification:
    category_id: int
    confidence: float
    reason: str


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


class BatchClassifier:
    """Returns one entry per transaction: a Classification, or None if the LLM could not
    produce a valid answer even after one retry. `LLMUnavailable` propagates."""

    def __init__(self, llm: LLM, catalog: Catalog) -> None:
        self._llm = llm
        self._catalog = catalog
        self._system = build_system_prompt(catalog)
        self._allowed = {category.id for category in catalog.assignable()}

    def classify(self, transactions: Sequence[Transaction]) -> list[Classification | None]:
        results = self._ask(transactions)
        failed = [index for index, result in enumerate(results) if result is None]
        if failed:
            retried = self._ask([transactions[index] for index in failed], retry=True)
            for index, result in zip(failed, retried, strict=True):
                results[index] = result
        return results

    def _ask(
        self, transactions: Sequence[Transaction], *, retry: bool = False
    ) -> list[Classification | None]:
        prompt = build_user_prompt(transactions)
        if retry:
            prompt = f"{prompt}\n\n{RETRY_NOTE}"
        try:
            raw = self._llm.generate_json(
                system=self._system,
                prompt=prompt,
                schema=response_schema(self._catalog, len(transactions)),
            )
        except InvalidLLMOutput:
            return [None] * len(transactions)
        return self._parse(raw, len(transactions))

    def _parse(self, raw: dict[str, Any], count: int) -> list[Classification | None]:
        items = raw.get("results")
        if not isinstance(items, list):
            return [None] * count

        occurrences = Counter(self._number(item) for item in items)
        results: list[Classification | None] = [None] * count
        for item in items:
            number = self._number(item)
            if number is None or not 1 <= number <= count or occurrences[number] > 1:
                continue
            results[number - 1] = self._validate(item)
        return results

    @staticmethod
    def _number(item: Any) -> int | None:
        """The n of a `ref` like "T3"; None if the item or its ref is unusable."""
        if not isinstance(item, dict):
            return None
        match = _REF.match(item["ref"]) if isinstance(item.get("ref"), str) else None
        return int(match.group(1)) if match else None

    def _validate(self, item: dict[str, Any]) -> Classification | None:
        category_id: Any = item.get("category_id")
        confidence: Any = item.get("confidence")
        reason: Any = item.get("reason")
        if not _is_int(category_id) or category_id not in self._allowed:
            return None
        if not _is_number(confidence) or not 0.0 <= confidence <= 1.0:
            return None
        if not isinstance(reason, str):
            return None
        return Classification(
            category_id=category_id,
            confidence=float(confidence),
            reason=" ".join(reason.split())[:_MAX_REASON],
        )
