"""Behavioral tests for PDFProcessingOrchestrator."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from bankstatements_core.config.processor_config import ExtractionConfig
from bankstatements_core.domain import ExtractionResult
from bankstatements_core.services.pdf_processing_orchestrator import (
    PDFProcessingOrchestrator,
)


def _make_orchestrator(extraction_orchestrator=None, year_filter_service=None):
    """Build a PDFProcessingOrchestrator with minimal required args."""
    return PDFProcessingOrchestrator(
        extraction_config=ExtractionConfig(table_top_y=100, table_bottom_y=700),
        column_names=["Date", "Details", "Debit", "Credit"],
        output_dir=Path(tempfile.mkdtemp()),
        repository=MagicMock(),
        extraction_orchestrator=extraction_orchestrator,
        year_filter_service=year_filter_service,
    )


class TestPDFWithTransactionsNotExcluded(unittest.TestCase):
    def _get_exclusion_reason(self, orch):
        """Extract the exclusion reason from the save_json_file call."""
        call_args_list = orch.repository.save_json_file.call_args_list
        for call in call_args_list:
            _, payload = call[0]
            if isinstance(payload, dict) and "excluded_files" in payload:
                return payload["excluded_files"][0]["reason"]
        return None

    def test_pdf_with_transactions_not_excluded(self):
        """A PDF with transactions present must NOT be excluded from output."""
        from bankstatements_core.domain.models.transaction import Transaction

        orch = _make_orchestrator()
        orch.pdf_discovery.discover_pdfs = MagicMock(
            return_value=[Path("/tmp/test.pdf")]
        )
        txn = Transaction(
            date="2024-01-01",
            details="Test",
            debit=None,
            credit="50.00",
            balance=None,
            filename="test.pdf",
        )
        orch.extraction_orchestrator.extract_from_pdf = MagicMock(
            return_value=ExtractionResult(
                transactions=[txn],
                page_count=1,
                iban=None,
                source_file=Path("/tmp/test.pdf"),
            )
        )
        results, pdf_count, _ = orch.process_all_pdfs(Path("/tmp"))
        reason = self._get_exclusion_reason(orch)
        self.assertIsNone(reason, "PDF with transactions must not be excluded")


class TestSaveCardNumbers(unittest.TestCase):
    """Tests for _save_card_numbers and cc.json output."""

    def _make_orchestrator_with_cc_result(self, card_number):
        from bankstatements_core.domain.models.transaction import Transaction

        orch = _make_orchestrator()
        orch.pdf_discovery.discover_pdfs = MagicMock(
            return_value=[Path("/tmp/cc_statement.pdf")]
        )
        txn = Transaction(
            date="2024-01-01",
            details="Purchase",
            debit="50.00",
            credit=None,
            balance=None,
            filename="cc_statement.pdf",
        )
        orch.extraction_orchestrator.extract_from_pdf = MagicMock(
            return_value=ExtractionResult(
                transactions=[txn],
                page_count=1,
                iban=None,
                source_file=Path("/tmp/cc_statement.pdf"),
                card_number=card_number,
            )
        )
        return orch

    def test_cc_json_written_with_masked_and_digest(self):
        """cc.json is written when a CC PDF is processed; entry has card_masked and card_digest."""
        import hashlib

        card_number = "4402 60** **** 9459"
        orch = self._make_orchestrator_with_cc_result(card_number)
        orch.process_all_pdfs(Path("/tmp"))

        cc_call = next(
            (
                c
                for c in orch.repository.save_json_file.call_args_list
                if "cc.json" in str(c[0][0])
            ),
            None,
        )
        self.assertIsNotNone(cc_call, "cc.json was not written")
        payload = cc_call[0][1]
        self.assertEqual(len(payload), 1)
        entry = payload[0]

        self.assertEqual(entry["pdf_filename"], "cc_statement.pdf")
        self.assertEqual(
            entry["card_masked"], "4402********9459"
        )  # 16 chars stripped → 8 middle stars
        self.assertEqual(len(entry["card_digest"]), 64)
        self.assertEqual(
            entry["card_digest"], hashlib.sha256(card_number.encode()).hexdigest()
        )

    def test_card_masked_strips_spaces_and_masks_middle(self):
        """card_masked: spaces removed, first-4 + asterisks + last-4."""
        orch = self._make_orchestrator_with_cc_result("440260****9459")
        orch.process_all_pdfs(Path("/tmp"))

        cc_call = next(
            (
                c
                for c in orch.repository.save_json_file.call_args_list
                if "cc.json" in str(c[0][0])
            ),
            None,
        )
        self.assertIsNotNone(cc_call)
        entry = cc_call[0][1][0]
        # "440260****9459" has no spaces → stripped is 14 chars → 6 middle stars
        self.assertEqual(entry["card_masked"], "4402******9459")
        self.assertNotIn(" ", entry["card_masked"])


class TestYearFilterInOrchestrator(unittest.TestCase):
    """Year filter applied per-PDF during extraction."""

    @staticmethod
    def _tx(date):
        from bankstatements_core.domain.models.transaction import Transaction

        return Transaction(
            date=date,
            details="x",
            debit="1.00",
            credit=None,
            balance="1.00",
            filename="s.pdf",
        )

    def _orch_with_result(self, transactions, iban=None, year_range=None):
        from bankstatements_core.services.transaction_year_filter import (
            TransactionYearFilterService,
        )

        svc = TransactionYearFilterService.from_range(year_range)
        orch = _make_orchestrator(year_filter_service=svc)
        orch.pdf_discovery.discover_pdfs = MagicMock(return_value=[Path("/tmp/s.pdf")])
        orch.extraction_orchestrator.extract_from_pdf = MagicMock(
            return_value=ExtractionResult(
                transactions=list(transactions),
                page_count=1,
                iban=iban,
                source_file=Path("/tmp/s.pdf"),
            )
        )
        return orch

    def _written(self, orch, name):
        return [
            c
            for c in orch.repository.save_json_file.call_args_list
            if name in str(c[0][0])
        ]

    def test_in_year_transactions_kept(self):
        orch = self._orch_with_result(
            [self._tx("01/06/2024"), self._tx("01/06/2025")],
            iban="IE00AIBK00000000003010",
            year_range=(2025, 2025),
        )
        results, _, _ = orch.process_all_pdfs(Path("/tmp"))
        self.assertEqual(len(results), 1)
        self.assertEqual([t.date for t in results[0].transactions], ["01/06/2025"])

    def test_pdf_with_no_in_year_txns_excluded_and_iban_omitted(self):
        orch = self._orch_with_result(
            [self._tx("01/06/2024")],
            iban="IE00AIBK00000000003010",
            year_range=(2025, 2025),
        )
        results, _, _ = orch.process_all_pdfs(Path("/tmp"))
        self.assertEqual(results, [])
        # ibans.json must NOT be written — no PDF contributed in-year data
        self.assertEqual(self._written(orch, "ibans.json"), [])
        # excluded_files.json records the PDF
        excluded = self._written(orch, "excluded_files.json")
        self.assertEqual(len(excluded), 1)
        reason = excluded[0][0][1]["excluded_files"][0]["reason"]
        self.assertIn("year", reason.lower())

    def test_unparseable_date_aborts_run(self):
        from bankstatements_core.exceptions import YearFilterError

        orch = self._orch_with_result(
            [self._tx("not-a-date")], iban=None, year_range=(2025, 2025)
        )
        with self.assertRaises(YearFilterError):
            orch.process_all_pdfs(Path("/tmp"))

    def test_no_filter_keeps_all_years(self):
        orch = self._orch_with_result(
            [self._tx("01/06/2024"), self._tx("01/06/2026")],
            iban="IE00AIBK00000000003010",
            year_range=None,
        )
        results, _, _ = orch.process_all_pdfs(Path("/tmp"))
        self.assertEqual(len(results), 1)
        self.assertEqual(len(results[0].transactions), 2)


class TestFailedPDFsRecorded(unittest.TestCase):
    """Unreadable and 0-page PDFs must be recorded, not silently dropped."""

    def _excluded_entries(self, orch):
        for call in orch.repository.save_json_file.call_args_list:
            _, payload = call[0]
            if isinstance(payload, dict) and "excluded_files" in payload:
                return payload["excluded_files"]
        return []

    def _run(self, side_effect=None, return_value=None):
        orch = _make_orchestrator()
        orch.pdf_discovery.discover_pdfs = MagicMock(
            return_value=[Path("/tmp/bad.pdf")]
        )
        orch.extraction_orchestrator.extract_from_pdf = MagicMock(
            side_effect=side_effect, return_value=return_value
        )
        results, pdf_count, pages_read = orch.process_all_pdfs(Path("/tmp"))
        return orch, results, pdf_count, pages_read

    def test_pdf_raising_oserror_is_recorded_in_excluded_files(self):
        orch, results, pdf_count, _ = self._run(
            side_effect=OSError("Failed to open PDF /tmp/bad.pdf")
        )
        entries = self._excluded_entries(orch)
        self.assertEqual(results, [])
        self.assertEqual(pdf_count, 1)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["filename"], "bad.pdf")
        self.assertEqual(entries[0]["path"], "/tmp/bad.pdf")
        self.assertIn("Failed to open PDF", entries[0]["reason"])
        self.assertEqual(entries[0]["pages"], 0)
        self.assertIn("timestamp", entries[0])
        self.assertEqual(orch.failed_pdf_count, 1)

    def test_zero_page_pdf_is_recorded_and_not_a_result(self):
        orch, results, _, _ = self._run(
            return_value=ExtractionResult(
                transactions=[],
                page_count=0,
                iban=None,
                source_file=Path("/tmp/bad.pdf"),
            )
        )
        entries = self._excluded_entries(orch)
        self.assertEqual(results, [])
        self.assertEqual(len(entries), 1)
        self.assertIn("0 pages", entries[0]["reason"])
        self.assertEqual(orch.failed_pdf_count, 1)

    def test_no_transactions_exclusion_is_not_counted_as_failure(self):
        orch, _, _, _ = self._run(
            return_value=ExtractionResult(
                transactions=[],
                page_count=2,
                iban=None,
                source_file=Path("/tmp/bad.pdf"),
            )
        )
        self.assertEqual(len(self._excluded_entries(orch)), 1)
        self.assertEqual(orch.failed_pdf_count, 0)

    def test_failed_count_resets_between_runs(self):
        orch, _, _, _ = self._run(side_effect=OSError("boom"))
        self.assertEqual(orch.failed_pdf_count, 1)
        orch.process_all_pdfs(Path("/tmp"))
        self.assertEqual(orch.failed_pdf_count, 1)
