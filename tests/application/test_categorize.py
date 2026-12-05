from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from taxa.application.dto import CategorizeRequest
from taxa.application.use_cases.categorize_transactions import CategorizeTransactions
from taxa.domain.catalog import Catalog, Category, Direction
from taxa.domain.categorization import Categorization, Source, Status
from taxa.domain.errors import InvalidLLMOutput, LLMUnavailable
from taxa.domain.transaction import Transaction
from tests.fakes.memory import (
    FakeLLM,
    InMemoryCategorizationRepository,
    InMemoryTransactionRepository,
    StaticCatalogProvider,
)


def category(id_: int, name: str, relevant: bool = True, hint: str = "") -> Category:
    return Category(
        id=id_,
        name=name,
        section="S",
        payment_relevant=relevant,
        direction=Direction.EXPENSE,
        hint=hint,
    )


CATALOG = Catalog(
    [
        category(13, "Krankenversicherung", hint="Krankenkasse, TK"),
        category(17, "Privathaftpflicht", hint="Haftpflicht"),
        category(25, "Behinderung Nachweis", relevant=False),
    ]
)


def tx(
    payee: str = "Muster AG",
    day: int = 1,
    month: int = 1,
    reason: str = "Beitrag",
    year: int = 2025,
    amount: str = "-12.90",
    index: int = 0,
) -> Transaction:
    return Transaction.create(
        booking_date=date(year, month, day),
        amount=Decimal(amount),
        payee=payee,
        reason=reason,
        occurrence_index=index,
        currency="EUR",
        source_doc_id="doc",
    )


def item(
    i: int, category_id: int = 13, confidence: Any = 0.9, reason: Any = "Passt"
) -> dict[str, Any]:
    return {"ref": f"T{i}", "category_id": category_id, "confidence": confidence, "reason": reason}


def answer(*items: dict[str, Any]) -> dict[str, Any]:
    return {"results": list(items)}


class Env:
    def __init__(self, *answers: Any, transactions: list[Transaction] | None = None) -> None:
        self.transactions = InMemoryTransactionRepository()
        self.categorizations = InMemoryCategorizationRepository()
        self.llm = FakeLLM(*answers)
        self.txs = transactions if transactions is not None else [tx()]
        self.transactions.add_many(self.txs)
        self.use_case = CategorizeTransactions(
            transactions=self.transactions,
            categorizations=self.categorizations,
            catalog=StaticCatalogProvider(CATALOG),
            llm=self.llm,
        )

    def run(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        return self.use_case.execute(CategorizeRequest(**kwargs))


def numbered_lines(prompt: str) -> list[str]:
    return [
        line
        for line in prompt.splitlines()
        if line.startswith("T") and line[1:2].isdigit() and " | " in line
    ]


# ---------------------------------------------------------------- prompts


def test_ac06_5_system_prompt_lists_assignable_categories_only() -> None:
    env = Env(answer(item(1)))
    env.run()

    system = env.llm.calls[0]["system"]
    assert "13" in system and "Krankenversicherung" in system
    assert "Krankenkasse, TK" in system and "expense" in system
    assert "17" in system and "Privathaftpflicht" in system
    assert "Nicht steuerrelevant" in system
    assert "Behinderung" not in system
    assert "JSON" in system


def test_ac06_5_schema_restricts_category_ids() -> None:
    env = Env(answer(item(1)))
    env.run()

    schema = env.llm.calls[0]["schema"]
    category_schema = schema["properties"]["results"]["items"]["properties"]["category_id"]
    assert category_schema["enum"] == [0, 13, 17]
    assert schema["required"] == ["results"]
    ref_schema = schema["properties"]["results"]["items"]["properties"]["ref"]
    assert ref_schema["enum"] == ["T1"]


def test_ac06_6_user_prompt_is_numbered_and_has_the_facts() -> None:
    first = tx("Muster Versicherung AG", reason="Beitrag Januar", amount="-45.90")
    second = tx("Beispiel GmbH", day=2, reason="Gehalt", amount="2500.00")
    env = Env(answer(item(1), item(2)), transactions=[first, second])
    env.run()

    lines = numbered_lines(env.llm.calls[0]["prompt"])
    assert lines == [
        "T1 | 2025-01-01 | -45.90 EUR | Muster Versicherung AG | Beitrag Januar",
        "T2 | 2025-01-02 | 2500.00 EUR | Beispiel GmbH | Gehalt",
    ]


def test_ac06_6_prompt_has_no_transaction_ids_and_masks_ibans() -> None:
    transaction = tx(reason="DE89 3704 0044 0532 0130 00 Beitrag, Konto DE89370400440532013000")
    env = Env(answer(item(1)), transactions=[transaction])
    env.run()

    prompt = env.llm.calls[0]["prompt"]
    assert transaction.id not in prompt
    assert transaction.id[:12] not in prompt
    assert "3704" not in prompt and "0532" not in prompt
    assert prompt.count("[IBAN]") == 2


# ---------------------------------------------------------------- results


def test_ac06_7_valid_answer_becomes_proposed_llm_categorization() -> None:
    env = Env(answer(item(1, 17, 0.85, "Haftpflichtbeitrag")))
    result = env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved == Categorization(
        transaction_id=env.txs[0].id,
        category_id=17,
        reason="Haftpflichtbeitrag",
        confidence=0.85,
        status=Status.PROPOSED,
        source=Source.LLM,
    )
    assert (result.categorized, result.needs_review, result.skipped) == (1, 0, 0)


def test_ac06_8_low_confidence_needs_review_but_keeps_suggestion() -> None:
    env = Env(answer(item(1, 13, 0.3, "unsicher")))
    result = env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.status, saved.confidence) == (13, Status.NEEDS_REVIEW, 0.3)
    assert (result.categorized, result.needs_review) == (1, 1)


def test_ac06_8_confidence_of_exactly_half_is_accepted() -> None:
    env = Env(answer(item(1, 13, 0.5)))
    env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None and saved.status is Status.PROPOSED


# ---------------------------------------------------------------- validation

INVALID_ITEMS = [
    pytest.param(item(2), id="index-out-of-range"),
    pytest.param(item(0), id="index-zero"),
    pytest.param(
        {"ref": "1", "category_id": 13, "confidence": 0.9, "reason": "x"}, id="ref-without-prefix"
    ),
    pytest.param(
        {"ref": "T01x", "category_id": 13, "confidence": 0.9, "reason": "x"}, id="ref-garbage"
    ),
    pytest.param(
        {"i": 1, "category_id": 13, "confidence": 0.9, "reason": "x"}, id="legacy-index-key"
    ),
    pytest.param(
        {"i": 36, "category_id": 36, "confidence": 1, "reason": "x"},
        id="category-copied-into-index",
    ),
    pytest.param(item(1, 25), id="non-assignable-category"),
    pytest.param(item(1, 999), id="unknown-category"),
    pytest.param(item(1, confidence=1.5), id="confidence-too-high"),
    pytest.param(item(1, confidence=-0.1), id="confidence-negative"),
    pytest.param(item(1, confidence="high"), id="confidence-not-a-number"),
    pytest.param(item(1, confidence=True), id="confidence-bool"),
    pytest.param(item(1, reason=123), id="reason-not-a-string"),
    pytest.param({"ref": "T1", "category_id": 13, "confidence": 0.9}, id="missing-reason"),
    pytest.param({"ref": 1, "category_id": 13, "confidence": 0.9, "reason": "x"}, id="ref-as-int"),
    pytest.param(
        {"ref": "T1", "category_id": "13", "confidence": 0.9, "reason": "x"},
        id="category-as-string",
    ),
    pytest.param("not-a-dict", id="item-not-a-dict"),
]


@pytest.mark.parametrize("bad", INVALID_ITEMS)
def test_ac06_9_invalid_item_is_retried_once(bad: Any) -> None:
    env = Env(answer(bad), answer(item(1, 17, 0.8, "zweiter Versuch")))
    env.run()

    assert len(env.llm.calls) == 2
    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.status, saved.reason) == (
        17,
        Status.PROPOSED,
        "zweiter Versuch",
    )


@pytest.mark.parametrize("bad", INVALID_ITEMS)
def test_ac06_9_still_invalid_after_retry_falls_back_to_needs_review(bad: Any) -> None:
    env = Env(answer(bad), answer(bad))
    result = env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None
    assert (saved.category_id, saved.confidence, saved.status) == (0, 0.0, Status.NEEDS_REVIEW)
    assert "fehlgeschlagen" in saved.reason
    assert saved.source is Source.LLM
    assert (result.categorized, result.needs_review) == (1, 1)


def test_ac06_9_missing_item_is_retried_and_only_the_failed_one_is_resent() -> None:
    txs = [tx("A", day=1), tx("B", day=2), tx("C", day=3)]
    env = Env(
        answer(item(1, 13), item(3, 17)), answer(item(1, 13, 0.7, "B nachgeholt")), transactions=txs
    )
    env.run()

    retry_lines = numbered_lines(env.llm.calls[1]["prompt"])
    assert len(retry_lines) == 1
    assert retry_lines[0].startswith("T1 | 2025-01-02") and "| B |" in retry_lines[0]
    assert env.categorizations.get(txs[1].id).reason == "B nachgeholt"  # type: ignore[union-attr]
    assert env.categorizations.get(txs[0].id).category_id == 13  # type: ignore[union-attr]
    assert env.categorizations.get(txs[2].id).category_id == 17  # type: ignore[union-attr]


def test_ac06_9_duplicate_index_is_ambiguous_and_retried() -> None:
    env = Env(answer(item(1, 13), item(1, 17)), answer(item(1, 17, 0.9, "klar")))
    env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None and (saved.category_id, saved.reason) == (17, "klar")


@pytest.mark.parametrize("payload", [{}, {"results": "nope"}, {"results": None}, {"foo": []}])
def test_ac06_9_wrong_top_level_shape_is_invalid(payload: dict[str, Any]) -> None:
    env = Env(payload, answer(item(1)))
    env.run()

    assert len(env.llm.calls) == 2
    assert env.categorizations.get(env.txs[0].id).status is Status.PROPOSED  # type: ignore[union-attr]


def test_ac06_10_non_json_answer_invalidates_whole_batch_then_retries() -> None:
    txs = [tx("A", day=1), tx("B", day=2)]
    env = Env(InvalidLLMOutput("nope"), answer(item(1), item(2, 17)), transactions=txs)
    env.run()

    assert len(numbered_lines(env.llm.calls[1]["prompt"])) == 2
    assert {c.status for c in env.categorizations.find_all()} == {Status.PROPOSED}


def test_ac06_10_non_json_twice_falls_back() -> None:
    env = Env(InvalidLLMOutput("nope"), InvalidLLMOutput("nope"))
    env.run()

    saved = env.categorizations.get(env.txs[0].id)
    assert saved is not None and saved.status is Status.NEEDS_REVIEW


def test_ac06_10_llm_unavailable_aborts_and_keeps_earlier_batches() -> None:
    txs = [tx("A", day=1), tx("B", day=2)]
    env = Env(answer(item(1, 13)), LLMUnavailable("ollama is down"), transactions=txs)

    with pytest.raises(LLMUnavailable, match="ollama is down"):
        env.run(batch_size=1)

    assert [c.transaction_id for c in env.categorizations.find_all()] == [txs[0].id]


# ---------------------------------------------------------------- batching & selection


def test_ac06_11_batches_of_at_most_batch_size() -> None:
    txs = [tx(f"P{n}", day=1 + n % 28, month=1 + n // 28, reason=f"r{n}") for n in range(25)]

    def echo(_: int, prompt: str) -> dict[str, Any]:
        return answer(*(item(int(line.split(" | ")[0][1:])) for line in numbered_lines(prompt)))

    env = Env(echo, echo, echo, transactions=txs)
    env.run()

    assert [len(numbered_lines(call["prompt"])) for call in env.llm.calls] == [10, 10, 5]
    assert len(env.categorizations.find_all()) == 25


def test_ac06_11_custom_batch_size() -> None:
    txs = [tx(f"P{n}", day=1 + n) for n in range(4)]
    env = Env(answer(item(1), item(2)), answer(item(1), item(2)), transactions=txs)
    env.run(batch_size=2)

    assert [len(numbered_lines(c["prompt"])) for c in env.llm.calls] == [2, 2]


def test_ac06_11_rejects_non_positive_batch_size() -> None:
    with pytest.raises(ValueError):
        Env().run(batch_size=0)


def test_ac06_12_locked_rows_are_never_sent_or_overwritten() -> None:
    confirmed, edited, fresh = tx("Confirmed", day=1), tx("Edited", day=2), tx("Fresh", day=3)
    env = Env(answer(item(1, 17)), transactions=[confirmed, edited, fresh])
    base = Categorization(confirmed.id, 13, "r", 0.9, Status.PROPOSED, Source.LLM)
    env.categorizations.save_many(
        [base.confirm(), Categorization(edited.id, 0, "r", 1.0, Status.EDITED, Source.USER)]
    )

    result = env.run(recategorize=True)

    prompt = env.llm.calls[0]["prompt"]
    assert "Confirmed" not in prompt and "Edited" not in prompt and "Fresh" in prompt
    assert env.categorizations.get(confirmed.id).status is Status.CONFIRMED  # type: ignore[union-attr]
    assert env.categorizations.get(edited.id).category_id == 0  # type: ignore[union-attr]
    assert (result.categorized, result.skipped) == (1, 2)


def test_ac06_13_proposed_kept_unless_recategorize() -> None:
    proposed, review, fresh = tx("Proposed", day=1), tx("Review", day=2), tx("Fresh", day=3)
    txs = [proposed, review, fresh]

    def prepare() -> Env:
        env = Env(answer(item(1, 17), item(2, 17)), transactions=txs)
        env.categorizations.save_many(
            [
                Categorization(proposed.id, 13, "alt", 0.9, Status.PROPOSED, Source.LLM),
                Categorization(review.id, 0, "alt", 0.0, Status.NEEDS_REVIEW, Source.LLM),
            ]
        )
        return env

    env = prepare()
    result = env.run()
    prompt = env.llm.calls[0]["prompt"]
    assert "Proposed" not in prompt and "Review" in prompt and "Fresh" in prompt
    assert env.categorizations.get(proposed.id).reason == "alt"  # type: ignore[union-attr]
    assert (result.categorized, result.skipped) == (2, 1)

    env = Env(answer(item(1, 17), item(2, 17), item(3, 17)), transactions=txs)
    env.categorizations.save_many(
        [
            Categorization(proposed.id, 13, "alt", 0.9, Status.PROPOSED, Source.LLM),
            Categorization(review.id, 0, "alt", 0.0, Status.NEEDS_REVIEW, Source.LLM),
        ]
    )
    result = env.run(recategorize=True)
    assert "Proposed" in env.llm.calls[0]["prompt"]
    assert (result.categorized, result.skipped) == (3, 0)
    assert env.categorizations.get(proposed.id).category_id == 17  # type: ignore[union-attr]


def test_ac06_14_nothing_to_do_means_no_llm_call() -> None:
    env = Env()  # FakeLLM without answers fails on any call
    env.categorizations.save_many(
        [Categorization(env.txs[0].id, 13, "r", 0.9, Status.PROPOSED, Source.LLM)]
    )

    result = env.run()

    assert env.llm.calls == []
    assert (result.categorized, result.needs_review, result.skipped) == (0, 0, 1)


def test_ac06_14_no_transactions_at_all() -> None:
    env = Env(transactions=[])

    result = env.run()

    assert (result.categorized, result.needs_review, result.skipped) == (0, 0, 0)
    assert env.llm.calls == []


def test_ac06_15_progress_is_reported_after_each_batch() -> None:
    txs = [tx(f"P{n}", day=1 + n) for n in range(5)]
    env = Env(answer(item(1), item(2)), answer(item(1), item(2)), answer(item(1)), transactions=txs)
    seen: list[tuple[int, int]] = []

    env.run(batch_size=2, on_progress=lambda done, total: seen.append((done, total)))

    assert seen == [(2, 5), (4, 5), (5, 5)]


def test_ac06_16_year_filter_limits_the_run() -> None:
    old, new = tx("Old", year=2024), tx("New", year=2025)
    env = Env(answer(item(1)), transactions=[old, new])

    env.run(year=2025)

    prompt = env.llm.calls[0]["prompt"]
    assert "New" in prompt and "Old" not in prompt
    assert env.categorizations.get(old.id) is None


def test_ac06_5_ref_enum_covers_exactly_the_batch() -> None:
    txs = [tx(f"P{n}", day=1 + n) for n in range(3)]
    env = Env(answer(item(1), item(2), item(3)), transactions=txs)
    env.run()

    items = env.llm.calls[0]["schema"]["properties"]["results"]["items"]["properties"]
    assert items["ref"]["enum"] == ["T1", "T2", "T3"]
    assert "ref" in env.llm.calls[0]["schema"]["properties"]["results"]["items"]["required"]


def test_ac06_5_system_prompt_warns_not_to_confuse_refs_and_category_ids() -> None:
    env = Env(answer(item(1)))
    env.run()

    assert "ref" in env.llm.calls[0]["system"] and "category list" in env.llm.calls[0]["system"]


def test_ac06_20_retry_prompt_differs_and_explains_the_problem() -> None:
    env = Env(answer({"i": 36, "category_id": 36, "confidence": 1, "reason": "x"}), answer(item(1)))
    env.run()

    first, second = (call["prompt"] for call in env.llm.calls)
    assert "previous answer was invalid" not in first
    assert second.startswith(first.split("\n\n")[0]) and "previous answer was invalid" in second
    assert numbered_lines(first) == numbered_lines(second)
