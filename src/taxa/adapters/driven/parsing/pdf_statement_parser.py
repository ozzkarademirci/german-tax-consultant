"""Parser for text-based PDFs: pdfplumber text -> local LLM -> raw transactions."""

from __future__ import annotations

from pathlib import Path

from taxa.adapters.driven.parsing.llm_transaction_extractor import (
    DEFAULT_MAX_CHARS,
    LlmTransactionExtractor,
)
from taxa.adapters.driven.parsing.pdfplumber_text_extractor import PdfplumberTextExtractor
from taxa.application.ports.driven import LLM
from taxa.domain.transaction import RawTransaction


class PdfStatementParser:
    def __init__(
        self,
        llm: LLM,
        text_extractor: PdfplumberTextExtractor | None = None,
        max_chars: int = DEFAULT_MAX_CHARS,
    ) -> None:
        self._text_extractor = text_extractor or PdfplumberTextExtractor()
        self._extractor = LlmTransactionExtractor(llm, max_chars=max_chars)

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() == ".pdf"

    def parse(self, path: Path) -> list[RawTransaction]:
        return self._extractor.extract(self._text_extractor.extract_pages(path))
