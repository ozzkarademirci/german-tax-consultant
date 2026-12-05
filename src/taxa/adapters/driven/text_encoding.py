"""Decoding of user-supplied text files (spreadsheet re-saves are often not UTF-8)."""

from __future__ import annotations


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")
