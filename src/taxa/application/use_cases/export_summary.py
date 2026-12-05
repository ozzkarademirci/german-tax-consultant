"""Write the summary to a file through the SummaryExporter port."""

from __future__ import annotations

from taxa.application.dto import ExportSummaryRequest, ExportSummaryResult, SummaryRequest
from taxa.application.ports.driven import SummaryExporter
from taxa.application.use_cases.build_summary import BuildSummary


class ExportSummary:
    def __init__(self, *, build_summary: BuildSummary, exporter: SummaryExporter) -> None:
        self._build_summary = build_summary
        self._exporter = exporter

    def execute(self, request: ExportSummaryRequest) -> ExportSummaryResult:
        rows = self._build_summary.execute(SummaryRequest(year=request.year)).rows
        self._exporter.export(rows, request.destination)
        return ExportSummaryResult(rows_written=len(rows), destination=request.destination)
