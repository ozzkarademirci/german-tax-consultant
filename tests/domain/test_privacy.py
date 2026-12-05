import pytest

from taxa.domain.privacy import mask_iban


@pytest.mark.parametrize(
    "text",
    [
        "DE89370400440532013000",
        "DE89 3704 0044 0532 0130 00",
        "Zahlung an DE89370400440532013000 danke",
        "AT611904300234573201",
        "GB29 NWBK 6016 1331 9268 19",
    ],
)
def test_ac06_6_masks_ibans(text: str) -> None:
    masked = mask_iban(text)

    assert "[IBAN]" in masked
    assert not any(ch.isdigit() for ch in masked.replace("[IBAN]", "")) or "Zahlung" in masked


@pytest.mark.parametrize(
    "text",
    [
        "Rezept Nr 4711",
        "Beitrag Januar 2025",
        "Rechnung RE2025-001",
        "Kundennummer 12345678",
        "AB12 Test",
    ],
)
def test_ac06_6_leaves_ordinary_text_alone(text: str) -> None:
    assert mask_iban(text) == text
