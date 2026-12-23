"""PDF Processing Orchestrator for bank statement extraction.

This module orchestrates the complete PDF processing pipeline including:
- PDF discovery
- Individual PDF extraction
- Error handling and exclusion tracking
- IBAN extraction and storage
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bankstatements_core.config.processor_config import ExtractionConfig
from bankstatements_core.domain import ExtractionResult
from bankstatements_core.services.pdf_discovery import pdf_key

if TYPE_CHECKING:
    from bankstatements_core.domain.protocols.services import (
        IPDFDiscovery,
        ITransactionFilter,
    )
    from bankstatements_core.patterns.repositories import (
        FileSystemTransactionRepository,
    )
    from bankstatements_core.services.extraction_orchestrator import (
        ExtractionOrchestrator,
    )
    from bankstatements_core.services.transaction_year_filter import (
        TransactionYearFilterService,
    )

logger = logging.getLogger(__name__)


class PDFProcessingOrchestrator:
    """Orchestrates PDF processing pipeline.

    Handles:
    - Discovery of PDF files in input directory
    - Processing each PDF with extraction orchestrator
    - Filtering extracted transactions
    - Tracking excluded files and IBANs
    - Error handling for failed PDFs
    """

    def __init__(  # noqa: PLR0913
        self,
        extraction_config: ExtractionConfig,
        column_names: list[str],
        output_dir: Path,
        repository: FileSystemTransactionRepository,
        pdf_discovery: IPDFDiscovery | None = None,
        extraction_orchestrator: ExtractionOrchestrator | None = None,
        filter_service: ITransactionFilter | None = None,
        year_filter_service: TransactionYearFilterService | None = None,
    ):
        """Initialize PDF processing orchestrator.

        Args:
            extraction_config: Configuration for PDF extraction
            column_names: List of column names for filtering
            output_dir: Directory to save IBAN and exclusion logs
            repository: Transaction repository for file I/O operations
            pdf_discovery: Service for discovering PDF files (optional, creates default if None)
            extraction_orchestrator: Service for extracting data from PDFs (optional, creates default if None)
            filter_service: Service for filtering transactions (optional, creates default if None)
            year_filter_service: Service for restricting transactions by year
                (optional; defaults to an include-all no-op filter)
        """
        from bankstatements_core.services.extraction_orchestrator import (  # noqa: PLC0415
            ExtractionOrchestrator,
        )
        from bankstatements_core.services.pdf_discovery import (  # noqa: PLC0415
            PDFDiscoveryService,
        )
        from bankstatements_core.services.transaction_filter import (  # noqa: PLC0415
            TransactionFilterService,
        )
        from bankstatements_core.services.transaction_year_filter import (  # noqa: PLC0415
            TransactionYearFilterService,
        )

        self.extraction_config = extraction_config
        self.column_names = column_names
        self.output_dir = output_dir
        self.repository = repository
        # Number of PDFs that could not be read in the last process_all_pdfs run
        self.failed_pdf_count = 0
        # Initialize services with provided instances or create defaults
        self.pdf_discovery = pdf_discovery or PDFDiscoveryService()
        self.extraction_orchestrator = (
            extraction_orchestrator
            or ExtractionOrchestrator(
                extraction_config=extraction_config,
            )
        )
        self.filter_service = filter_service or TransactionFilterService(column_names)
        self.year_filter_service = (
            year_filter_service or TransactionYearFilterService.from_range(None)
        )

    def process_all_pdfs(
        self, input_dir: Path, recursive: bool = False
    ) -> tuple[list[ExtractionResult], int, int]:
        """Process all PDF files in the input directory.

        Args:
            input_dir: Directory containing PDF files
            recursive: Whether to search subdirectories recursively

        Returns:
            Tuple of (results, pdf_count, pages_read) where pdf_count is total PDFs
            discovered (including excluded/failed), results contains one ExtractionResult
            per successfully processed PDF, and pages_read is the total page count across
            all PDFs attempted (including excluded ones).
        """
        # Discover PDF files
        pdf_files = self.pdf_discovery.discover_pdfs(input_dir, recursive=recursive)

        results: list[ExtractionResult] = []
        pages_read = 0
        pdf_ibans: dict[str, str] = {}
        pdf_card_numbers: dict[str, str] = {}
        excluded_files: list[dict[str, Any]] = []
        self.failed_pdf_count = 0

        # Process each PDF
        for idx, pdf in enumerate(pdf_files, 1):
            logger.info("Processing PDF %d of %d", idx, len(pdf_files))
            key = pdf_key(pdf, input_dir)

            try:
                result = self._extract_readable_pdf(pdf)
                pages_read += result.page_count

                self._apply_pdf_key(result, pdf, key)

                # Check if should be excluded (no IBAN and no data)
                if (
                    result.iban is None
                    and len(result.transactions) == 0
                    and result.page_count > 0
                ):
                    reason = "Could not be processed - no transactions extracted"
                    log_detail = "No transactions extracted"
                    excluded_files.append(
                        {
                            "filename": key,
                            "path": str(pdf),
                            "reason": reason,
                            "timestamp": datetime.now().isoformat(),
                            "pages": result.page_count,
                        }
                    )
                    logger.warning(
                        "PDF %d (%s) could not be processed: %s",
                        idx,
                        pdf.name,
                        log_detail,
                    )
                    continue

                # Store IBAN if found
                if result.iban:
                    pdf_ibans[key] = result.iban

                # Store card number if found
                if result.card_number:
                    pdf_card_numbers[key] = result.card_number

                # Apply filters to extracted rows
                filtered_rows = self.filter_service.apply_all_filters(
                    result.transactions
                )

                # Apply the optional year filter. When no year is configured this
                # is a no-op. When active, it may raise YearFilterError on an
                # undeterminable date, which bubbles up to abort the run.
                filtered_rows = self.year_filter_service.filter(filtered_rows, pdf.name)
                result.transactions = filtered_rows

                # When a year filter is active and removes every transaction, the
                # PDF did not contribute to the selected year(s). Exclude it so
                # ibans.json / cc.json reflect only PDFs with in-year data.
                if self.year_filter_service.is_active and not filtered_rows:
                    pdf_ibans.pop(key, None)
                    pdf_card_numbers.pop(key, None)
                    excluded_files.append(
                        {
                            "filename": key,
                            "path": str(pdf),
                            "reason": "No transactions in the configured filter year(s)",
                            "timestamp": datetime.now().isoformat(),
                            "pages": result.page_count,
                        }
                    )
                    logger.warning(
                        "PDF %d (%s) excluded: no transactions in the configured filter year(s)",
                        idx,
                        pdf.name,
                    )
                    continue

                logger.info(
                    "Successfully processed PDF %d: %d transactions extracted",
                    idx,
                    len(filtered_rows),
                )
                results.append(result)

            except (OSError, ValueError, AttributeError, KeyError) as e:
                # Expected errors: file I/O, invalid PDF structure, missing attributes, missing keys
                logger.error(
                    "Failed to process PDF %d: %s. Continuing with next file.",
                    idx,
                    str(e),
                )
                self._record_failed_pdf(
                    excluded_files, pdf, f"Failed to process PDF: {e}", key
                )
                continue
            # Let unexpected errors bubble up

        # Save IBANs to output file
        if pdf_ibans:
            self._save_ibans(pdf_ibans)

        # Save card numbers to output file
        if pdf_card_numbers:
            self._save_card_numbers(pdf_card_numbers)

        # Save excluded files to JSON log
        if excluded_files:
            self._save_excluded_files(excluded_files)

        return results, len(pdf_files), pages_read

    @staticmethod
    def _apply_pdf_key(result: ExtractionResult, pdf: Path, key: str) -> None:
        """Make transaction filenames match the PDF key.

        Same-named PDFs in different subfolders must stay distinguishable
        downstream (grouping looks transactions up by filename).
        """
        if key == pdf.name:
            return
        for tx in result.transactions:
            if tx.filename == pdf.name:
                tx.filename = key

    def _extract_readable_pdf(self, pdf: Path) -> ExtractionResult:
        """Extract a PDF, treating a PDF with no readable pages as a failure.

        A truncated or corrupt PDF can open successfully yet expose 0 pages.

        Raises:
            ValueError: If the PDF has 0 readable pages
        """
        result = self.extraction_orchestrator.extract_from_pdf(pdf)
        if result.page_count == 0:
            raise ValueError("Could not be read - 0 pages")
        return result

    def _record_failed_pdf(
        self,
        excluded_files: list[dict[str, Any]],
        pdf: Path,
        reason: str,
        key: str | None = None,
    ) -> None:
        """Record an unreadable PDF in the excluded-files log and count it."""
        self.failed_pdf_count += 1
        excluded_files.append(
            {
                "filename": key or pdf.name,
                "path": str(pdf),
                "reason": reason,
                "timestamp": datetime.now().isoformat(),
                "pages": 0,
            }
        )

    def _save_ibans(self, pdf_ibans: dict[str, str]) -> None:
        """Save extracted IBANs to JSON file.

        Args:
            pdf_ibans: Dictionary mapping PDF filenames to IBANs
        """
        ibans_path = self.output_dir / "ibans.json"
        logger.info("Saving %d IBANs to: %s", len(pdf_ibans), ibans_path)

        # Convert to list format without persisting raw IBANs (PII protection)
        iban_list: list[dict[str, str]] = []
        for filename, iban in pdf_ibans.items():
            masked = f"{iban[:4]}{'*' * (len(iban) - 8)}{iban[-4:]}"
            iban_list.append({"pdf_filename": filename, "iban_masked": masked})

        self.repository.save_json_file(ibans_path, iban_list)

    def _save_card_numbers(self, pdf_card_numbers: dict[str, str]) -> None:
        """Save extracted card numbers to JSON file.

        Args:
            pdf_card_numbers: Dictionary mapping PDF filenames to card numbers
        """
        cc_path = self.output_dir / "cc.json"
        logger.info("Saving %d card numbers to: %s", len(pdf_card_numbers), cc_path)

        cc_list: list[dict[str, str]] = []
        for filename, card_number in pdf_card_numbers.items():
            cleaned = card_number.replace(" ", "")
            masked = f"{cleaned[:4]}{'*' * (len(cleaned) - 8)}{cleaned[-4:]}"
            cc_list.append({"pdf_filename": filename, "card_masked": masked})

        self.repository.save_json_file(cc_path, cc_list)

    def _save_excluded_files(self, excluded_files: list[dict[str, Any]]) -> None:
        """Save excluded files log to JSON.

        Args:
            excluded_files: List of excluded file metadata
        """
        excluded_path = self.output_dir / "excluded_files.json"
        logger.info(
            "Saving %d excluded files to: %s", len(excluded_files), excluded_path
        )

        # Add summary metadata
        excluded_log = {
            "summary": {
                "total_excluded": len(excluded_files),
                "generated_at": datetime.now().isoformat(),
                "note": (
                    "Files excluded from processing due to "
                    "missing IBAN or no extractable data"
                ),
            },
            "excluded_files": excluded_files,
        }

        self.repository.save_json_file(excluded_path, excluded_log)

        logger.warning(
            "%d PDFs were excluded (see %s for details)",
            len(excluded_files),
            excluded_path,
        )
