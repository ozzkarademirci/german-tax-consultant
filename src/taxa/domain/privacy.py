"""Data minimization helpers for anything that leaves the core (e.g. LLM prompts)."""

from __future__ import annotations

import re

# 2 letters + 2 check digits + 11..30 alphanumerics, optionally in groups of 4 separated by spaces.
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")


def mask_iban(text: str) -> str:
    return _IBAN.sub("[IBAN]", text)
