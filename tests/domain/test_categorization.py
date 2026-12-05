import pytest

from taxa.domain.categorization import Categorization, Source, Status


def make(status: Status = Status.PROPOSED, confidence: float = 0.8) -> Categorization:
    return Categorization(
        transaction_id="t1",
        category_id=13,
        reason="Beitrag Krankenversicherung",
        confidence=confidence,
        status=status,
        source=Source.LLM,
    )


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_ac06_1_confidence_must_be_between_0_and_1(bad: float) -> None:
    with pytest.raises(ValueError):
        make(confidence=bad)


@pytest.mark.parametrize("ok", [0.0, 0.5, 1.0])
def test_ac06_1_accepts_boundary_confidence(ok: float) -> None:
    assert make(confidence=ok).confidence == ok


def test_ac06_2_edit_sets_user_override() -> None:
    edited = make().edit(0)
    assert (edited.category_id, edited.status, edited.source, edited.confidence) == (
        0,
        Status.EDITED,
        Source.USER,
        1.0,
    )
    assert edited.transaction_id == "t1"


def test_ac06_3_confirm_keeps_category() -> None:
    confirmed = make().confirm()
    assert confirmed.category_id == 13
    assert confirmed.status is Status.CONFIRMED


@pytest.mark.parametrize(
    ("status", "locked"),
    [
        (Status.PROPOSED, False),
        (Status.NEEDS_REVIEW, False),
        (Status.CONFIRMED, True),
        (Status.EDITED, True),
    ],
)
def test_ac06_4_locked_statuses(status: Status, locked: bool) -> None:
    assert make(status=status).is_locked is locked
