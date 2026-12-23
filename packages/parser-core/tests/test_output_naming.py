"""Tests for output file naming collisions (BUG-1) and ibans/cc/excluded keys (NEW-3)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from bankstatements_core.config.processor_config import (
    ExtractionConfig,
    ProcessorConfig,
)
from bankstatements_core.domain import ExtractionResult
from bankstatements_core.domain.converters import dicts_to_transactions
from bankstatements_core.processor import BankStatementProcessor
from bankstatements_core.services.pdf_processing_orchestrator import (
    PDFProcessingOrchestrator,
)


def _txns(filename: str, details: str):
    return dicts_to_transactions(
        [
            {
                "Date": "01/01/24",
                "Details": details,
                "Debit €": "10.00",
                "Filename": filename,
            }
        ]
    )


def _processor(tmp_path: Path) -> BankStatementProcessor:
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()
    config = ProcessorConfig(
        input_dir=input_dir,
        output_dir=output_dir,
        extraction=ExtractionConfig(table_top_y=100, table_bottom_y=700),
    )
    return BankStatementProcessor(config=config)


def test_bank_and_cc_sharing_last4_write_distinct_files(tmp_path: Path):
    """BUG-1: bank IBAN ...1234 and card ...1234 must not overwrite each other."""
    processor = _processor(tmp_path)
    bank = ExtractionResult(
        transactions=_txns("bank.pdf", "BANKROW"),
        page_count=1,
        iban="IE29AIBK93115212341234",
        source_file=Path("bank.pdf"),
    )
    cc = ExtractionResult(
        transactions=_txns("cc.pdf", "CCROW"),
        page_count=1,
        iban=None,
        source_file=Path("cc.pdf"),
        card_number="**** **** **** 1234",
    )

    with patch.object(processor, "_process_all_pdfs", return_value=([bank, cc], 2, 2)):
        result = processor.run()

    bank_csv = Path(result["1234_csv_path"])
    cc_csv = Path(result["cc_1234_csv_path"])
    assert bank_csv != cc_csv
    assert bank_csv.exists() and cc_csv.exists()
    assert "BANKROW" in bank_csv.read_text(encoding="utf-8")
    assert "CCROW" not in bank_csv.read_text(encoding="utf-8")
    assert "CCROW" in cc_csv.read_text(encoding="utf-8")
    assert cc_csv.name == "bank_statements_cc_1234.csv"
    assert bank_csv.name == "bank_statements_1234.csv"


def test_cc_unknown_group_does_not_collide_with_bank_unknown(tmp_path: Path):
    """BUG-1: CC 'unknown' group and anonymous bank 'unknown' group stay separate."""
    processor = _processor(tmp_path)
    anon_bank_txns = _txns("", "ANONBANK")
    bank = ExtractionResult(
        transactions=anon_bank_txns,
        page_count=1,
        iban=None,
        source_file=Path("bank.pdf"),
    )
    cc = ExtractionResult(
        transactions=_txns("cc.pdf", "CCROW"),
        page_count=1,
        iban=None,
        source_file=Path("cc.pdf"),
        card_number="unknown",
    )

    with patch.object(processor, "_process_all_pdfs", return_value=([bank, cc], 2, 2)):
        result = processor.run()

    bank_csv = Path(result["unknown_csv_path"])
    cc_csv = Path(result["cc_unknown_csv_path"])
    assert bank_csv != cc_csv
    assert "ANONBANK" in bank_csv.read_text(encoding="utf-8")
    assert "CCROW" in cc_csv.read_text(encoding="utf-8")


def _orchestrator(output_dir: Path) -> PDFProcessingOrchestrator:
    orch = PDFProcessingOrchestrator(
        extraction_config=ExtractionConfig(),
        column_names=["Date"],
        output_dir=output_dir,
        repository=MagicMock(),
    )
    orch.year_filter_service = MagicMock(is_active=False)
    orch.year_filter_service.filter = lambda rows, name: rows
    return orch


def _saved(orch: PDFProcessingOrchestrator, name: str):
    call = next(
        c for c in orch.repository.save_json_file.call_args_list if name in str(c[0][0])
    )
    return call[0][1]


def test_same_named_pdfs_in_subfolders_get_distinct_ibans_and_cc_entries(
    tmp_path: Path,
):
    """NEW-3: ibans.json / cc.json keyed by relative POSIX path, not pdf.name."""
    input_dir = tmp_path / "input"
    (input_dir / "a").mkdir(parents=True)
    (input_dir / "b").mkdir()
    pdfs = [input_dir / "a" / "statement.pdf", input_dir / "b" / "statement.pdf"]

    results = {
        pdfs[0]: ExtractionResult(
            transactions=_txns("statement.pdf", "A"),
            page_count=1,
            iban="IE29AIBK93115212341111",
            source_file=pdfs[0],
        ),
        pdfs[1]: ExtractionResult(
            transactions=_txns("statement.pdf", "B"),
            page_count=1,
            iban="IE29AIBK93115212342222",
            source_file=pdfs[1],
        ),
    }
    orch = _orchestrator(tmp_path / "out")
    orch.pdf_discovery.discover_pdfs = MagicMock(return_value=pdfs)
    orch.extraction_orchestrator.extract_from_pdf = MagicMock(
        side_effect=lambda p: results[p]
    )
    orch.process_all_pdfs(input_dir, recursive=True)

    ibans = _saved(orch, "ibans.json")
    assert sorted(e["pdf_filename"] for e in ibans) == [
        "a/statement.pdf",
        "b/statement.pdf",
    ]

    ccs = {
        pdfs[0]: ExtractionResult(
            transactions=_txns("statement.pdf", "A"),
            page_count=1,
            iban=None,
            source_file=pdfs[0],
            card_number="**** **** **** 1111",
        ),
        pdfs[1]: ExtractionResult(
            transactions=_txns("statement.pdf", "B"),
            page_count=1,
            iban=None,
            source_file=pdfs[1],
            card_number="**** **** **** 2222",
        ),
    }
    orch2 = _orchestrator(tmp_path / "out2")
    orch2.pdf_discovery.discover_pdfs = MagicMock(return_value=pdfs)
    orch2.extraction_orchestrator.extract_from_pdf = MagicMock(
        side_effect=lambda p: ccs[p]
    )
    orch2.process_all_pdfs(input_dir, recursive=True)
    cc = _saved(orch2, "cc.json")
    assert sorted(e["pdf_filename"] for e in cc) == [
        "a/statement.pdf",
        "b/statement.pdf",
    ]


def test_excluded_files_entries_use_relative_posix_path(tmp_path: Path):
    """NEW-3: excluded_files.json 'filename' is the relative POSIX path."""
    input_dir = tmp_path / "input"
    (input_dir / "a").mkdir(parents=True)
    (input_dir / "b").mkdir()
    pdfs = [input_dir / "a" / "statement.pdf", input_dir / "b" / "statement.pdf"]
    orch = _orchestrator(tmp_path / "out")
    orch.pdf_discovery.discover_pdfs = MagicMock(return_value=pdfs)
    orch.extraction_orchestrator.extract_from_pdf = MagicMock(
        side_effect=lambda p: ExtractionResult(
            transactions=[], page_count=1, iban=None, source_file=p
        )
    )
    orch.process_all_pdfs(input_dir, recursive=True)
    excluded = _saved(orch, "excluded_files.json")["excluded_files"]
    assert sorted(e["filename"] for e in excluded) == [
        "a/statement.pdf",
        "b/statement.pdf",
    ]


def test_same_named_pdfs_keep_distinct_transaction_filenames(tmp_path: Path):
    """NEW-3: transaction filenames match the ibans.json keys so grouping stays correct."""
    input_dir = tmp_path / "input"
    (input_dir / "a").mkdir(parents=True)
    (input_dir / "b").mkdir()
    pdfs = [input_dir / "a" / "statement.pdf", input_dir / "b" / "statement.pdf"]
    results = {
        pdf: ExtractionResult(
            transactions=_txns("statement.pdf", pdf.parent.name),
            page_count=1,
            iban=iban,
            source_file=pdf,
        )
        for pdf, iban in zip(
            pdfs, ["IE29AIBK93115212341111", "IE29AIBK93115212342222"], strict=True
        )
    }
    orch = _orchestrator(tmp_path / "out")
    orch.pdf_discovery.discover_pdfs = MagicMock(return_value=pdfs)
    orch.extraction_orchestrator.extract_from_pdf = MagicMock(
        side_effect=lambda p: results[p]
    )
    out, _, _ = orch.process_all_pdfs(input_dir, recursive=True)
    assert sorted(r.transactions[0].filename for r in out) == [
        "a/statement.pdf",
        "b/statement.pdf",
    ]
