"""Extracts the text layer of a PDF, page by page."""

from __future__ import annotations

from pathlib import Path

import pdfplumber

from taxa.domain.errors import DocumentNotFound, NoTextLayer, UnsupportedFormat


class PdfplumberTextExtractor:
    def extract_pages(self, path: Path) -> list[str]:
        try:
            with pdfplumber.open(path) as pdf:
                pages = [page.extract_text() or "" for page in pdf.pages]
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            raise DocumentNotFound(f"file not found or unreadable: {path.name}") from None
        except Exception:
            raise UnsupportedFormat(f"{path.name} is not a readable PDF") from None

        if not any(page.strip() for page in pages):
            raise NoTextLayer(
                f"{path.name} has no text layer (scanned PDFs are not supported yet); "
                "export a text PDF or a CSV instead"
            )
        return pages
