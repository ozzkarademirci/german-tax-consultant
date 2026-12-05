"""Read a reviewed sheet and apply the user's edits."""

from __future__ import annotations

from taxa.application.dto import ImportReviewRequest, ImportReviewResult, ReviewRequest
from taxa.application.ports.driven import ReviewSheet
from taxa.application.use_cases.review_categorization import ReviewCategorization


class ImportReviewSheet:
    def __init__(self, *, sheet: ReviewSheet, review: ReviewCategorization) -> None:
        self._sheet = sheet
        self._review = review

    def execute(self, request: ImportReviewRequest) -> ImportReviewResult:
        contents = self._sheet.read(request.source)
        result = self._review.execute(ReviewRequest(edits=contents.edits))
        return ImportReviewResult(
            updated=result.updated,
            unchanged=result.unchanged,
            errors=[*contents.errors, *result.errors],
        )
