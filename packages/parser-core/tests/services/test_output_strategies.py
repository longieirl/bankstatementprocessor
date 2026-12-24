# packages/parser-core/tests/services/test_output_strategies.py
"""Tests for output format strategies — concrete write behaviour."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
import pytest

from bankstatements_core.config.app_config import AppConfig, ConfigurationError
from bankstatements_core.patterns.factories import ProcessorFactory
from bankstatements_core.patterns.strategies import (
    CSVOutputStrategy,
    ExcelOutputStrategy,
    JSONOutputStrategy,
)

try:
    import openpyxl

    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


@pytest.mark.skipif(not OPENPYXL_AVAILABLE, reason="openpyxl not installed")
class TestExcelOutputStrategy(unittest.TestCase):
    def setUp(self):
        self.strategy = ExcelOutputStrategy()
        self.temp_dir = TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)
        self.transactions = [
            {
                "Date": "01/01/2024",
                "Details": "Purchase 1",
                "Debit": "€100.00",
                "Credit": "",
            },
            {
                "Date": "02/01/2024",
                "Details": "Purchase 2",
                "Debit": "€50.00",
                "Credit": "",
            },
            {
                "Date": "03/01/2024",
                "Details": "Refund",
                "Debit": "",
                "Credit": "€25.00",
            },
        ]
        self.column_names = ["Date", "Details", "Debit", "Credit"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_write_excel_basic(self):
        file_path = self.temp_path / "test.xlsx"
        self.strategy.write(
            self.transactions, file_path, self.column_names, include_totals=False
        )
        self.assertTrue(file_path.exists())
        df = pd.read_excel(file_path, sheet_name="Transactions")
        self.assertEqual(len(df), 3)
        self.assertListEqual(list(df.columns), self.column_names)

    def test_write_excel_with_totals(self):
        file_path = self.temp_path / "test_totals.xlsx"
        from bankstatements_core.services.totals_calculator import ColumnTotalsService

        df = pd.DataFrame(self.transactions)
        totals_service = ColumnTotalsService(["debit", "credit"])
        totals = totals_service.calculate(df)
        totals_row = totals_service.format_totals_row(totals, self.column_names)
        self.strategy.write(
            self.transactions,
            file_path,
            self.column_names,
            include_totals=True,
            totals_columns=["debit", "credit"],
            totals_row=totals_row,
        )
        self.assertTrue(file_path.exists())
        df = pd.read_excel(file_path, sheet_name="Transactions")
        # 3 transactions + 1 empty row + 1 totals row = 5
        self.assertEqual(len(df), 5)
        self.assertEqual(df.iloc[0]["Date"], "01/01/2024")
        self.assertEqual(df.iloc[4]["Date"], "TOTAL")

    def test_excel_file_extension(self):
        file_path = self.temp_path / "bank_statements.xlsx"
        self.strategy.write(self.transactions, file_path, self.column_names)
        self.assertTrue(file_path.exists())
        self.assertEqual(file_path.suffix, ".xlsx")

    def test_numeric_columns_written_as_numbers(self):
        file_path = self.temp_path / "test_numeric.xlsx"
        self.strategy.write(self.transactions, file_path, self.column_names)
        workbook = openpyxl.load_workbook(file_path)
        worksheet = workbook["Transactions"]
        debit_cell = worksheet["C2"]
        self.assertIsInstance(debit_cell.value, (int, float))
        self.assertAlmostEqual(debit_cell.value, 100.0, places=2)
        debit_cell2 = worksheet["C3"]
        self.assertIsInstance(debit_cell2.value, (int, float))
        self.assertAlmostEqual(debit_cell2.value, 50.0, places=2)
        credit_cell = worksheet["D4"]
        self.assertIsInstance(credit_cell.value, (int, float))
        self.assertAlmostEqual(credit_cell.value, 25.0, places=2)
        empty_credit = worksheet["D2"]
        self.assertIsNone(empty_credit.value)
        date_cell = worksheet["A2"]
        self.assertIsInstance(date_cell.value, str)
        workbook.close()

    def test_number_formatting_applied(self):
        file_path = self.temp_path / "test_formatting.xlsx"
        self.strategy.write(self.transactions, file_path, self.column_names)
        workbook = openpyxl.load_workbook(file_path)
        worksheet = workbook["Transactions"]
        self.assertIn("#,##0", worksheet["C2"].number_format)
        self.assertIn("#,##0", worksheet["D4"].number_format)
        workbook.close()


class TestOutputFormatConfiguration(unittest.TestCase):
    def test_single_format_csv(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": "csv"}):
            config = AppConfig.from_env()
            self.assertEqual(config.output_formats, ["csv"])

    def test_single_format_excel(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": "excel"}):
            config = AppConfig.from_env()
            self.assertEqual(config.output_formats, ["excel"])

    def test_multiple_formats(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": "csv,excel"}):
            config = AppConfig.from_env()
            self.assertIn("csv", config.output_formats)
            self.assertIn("excel", config.output_formats)

    def test_all_formats(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": "csv,json,excel"}):
            config = AppConfig.from_env()
            self.assertEqual(len(config.output_formats), 3)
            self.assertIn("csv", config.output_formats)
            self.assertIn("json", config.output_formats)
            self.assertIn("excel", config.output_formats)

    def test_invalid_format_raises_error(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": "csv,invalid"}):
            with self.assertRaises(ConfigurationError) as context:
                AppConfig.from_env()
            self.assertIn("Invalid output format", str(context.exception))
            self.assertIn("invalid", str(context.exception))

    def test_empty_format_raises_error(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": ""}):
            with self.assertRaises(ConfigurationError) as context:
                AppConfig.from_env()
            self.assertIn("At least one output format", str(context.exception))

    def test_default_formats(self):
        with patch.dict("os.environ", {}, clear=True):
            config = AppConfig.from_env()
            self.assertIn("csv", config.output_formats)
            self.assertEqual(len(config.output_formats), 1)

    def test_formats_with_whitespace(self):
        with patch.dict("os.environ", {"OUTPUT_FORMATS": " csv , excel , json "}):
            config = AppConfig.from_env()
            self.assertEqual(len(config.output_formats), 3)
            for fmt in config.output_formats:
                self.assertEqual(fmt, fmt.strip())


class TestOutputFormatIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)
        self.input_dir = self.temp_path / "input"
        self.output_dir = self.temp_path / "output"
        self.input_dir.mkdir()
        self.output_dir.mkdir()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_processor_with_multiple_formats(self):
        with patch.dict(
            "os.environ",
            {
                "INPUT_DIR": str(self.input_dir),
                "OUTPUT_DIR": str(self.output_dir),
                "OUTPUT_FORMATS": "csv,json,excel",
            },
        ):
            config = AppConfig.from_env()
            processor = ProcessorFactory.create_from_config(config)
            self.assertIn("csv", processor.output_strategies)
            self.assertIn("json", processor.output_strategies)
            self.assertIn("excel", processor.output_strategies)
            self.assertIsInstance(processor.output_strategies["csv"], CSVOutputStrategy)
            self.assertIsInstance(
                processor.output_strategies["json"], JSONOutputStrategy
            )
            self.assertIsInstance(
                processor.output_strategies["excel"], ExcelOutputStrategy
            )

    def test_factory_creates_correct_strategies(self):
        with patch.dict(
            "os.environ",
            {
                "INPUT_DIR": str(self.input_dir),
                "OUTPUT_DIR": str(self.output_dir),
                "OUTPUT_FORMATS": "csv,excel",
            },
        ):
            config = AppConfig.from_env()
            processor = ProcessorFactory.create_from_config(config)
            self.assertIn("csv", processor.output_strategies)
            self.assertIn("excel", processor.output_strategies)
            self.assertEqual(len(processor.output_strategies), 2)

    def test_processor_default_strategies(self):
        with patch.dict(
            "os.environ",
            {"INPUT_DIR": str(self.input_dir), "OUTPUT_DIR": str(self.output_dir)},
            clear=True,
        ):
            config = AppConfig.from_env()
            processor = ProcessorFactory.create_from_config(config)
            self.assertIn("csv", processor.output_strategies)
            self.assertEqual(len(processor.output_strategies), 1)

    def test_custom_strategies_injection(self):
        with patch.dict(
            "os.environ",
            {"INPUT_DIR": str(self.input_dir), "OUTPUT_DIR": str(self.output_dir)},
        ):
            config = AppConfig.from_env()
            custom_strategies = {
                "csv": CSVOutputStrategy(),
                "excel": ExcelOutputStrategy(),
            }
            processor = ProcessorFactory.create_from_config(
                config, output_strategies=custom_strategies
            )
            self.assertEqual(len(processor.output_strategies), 2)
            self.assertIn("csv", processor.output_strategies)
            self.assertIn("excel", processor.output_strategies)


class TestStrategyBackwardCompatibility(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)
        self.input_dir = self.temp_path / "input"
        self.output_dir = self.temp_path / "output"
        self.input_dir.mkdir()
        self.output_dir.mkdir()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_default_behavior_unchanged(self):
        with patch.dict(
            "os.environ",
            {"INPUT_DIR": str(self.input_dir), "OUTPUT_DIR": str(self.output_dir)},
            clear=True,
        ):
            config = AppConfig.from_env()
            processor = ProcessorFactory.create_from_config(config)
            self.assertEqual(len(processor.output_strategies), 1)
            self.assertIn("csv", processor.output_strategies)

    def test_processor_direct_instantiation_still_works(self):
        from bankstatements_core.config.processor_config import (
            ExtractionConfig,
            ProcessorConfig,
        )
        from bankstatements_core.pdf_table_extractor import get_columns_config
        from bankstatements_core.processor import BankStatementProcessor

        columns = get_columns_config()
        config = ProcessorConfig(
            input_dir=self.input_dir,
            output_dir=self.output_dir,
            extraction=ExtractionConfig(columns=columns),
        )
        processor = BankStatementProcessor(config=config)
        self.assertIn("csv", processor.output_strategies)
        self.assertIn("json", processor.output_strategies)


if __name__ == "__main__":
    unittest.main()


FORMULA_PAYLOADS = [
    '=HYPERLINK("http://evil.example","click")',
    "+cmd|' /C calc'!A0",
    "-2+3",
    "@SUM(1+1)",
    "\t=1+1",
    "\r=1+1",
]


class TestCSVFormulaInjection(unittest.TestCase):
    """SEC-1: CSV text cells starting with formula triggers are neutralised."""

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "out.csv"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_read(self, rows):
        import csv

        CSVOutputStrategy().write(rows, self.path, ["Date", "Details", "Debit"])
        with open(self.path, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def test_formula_description_prefixed_with_quote(self):
        rows = self._write_read(
            [{"Date": "01/01/2024", "Details": FORMULA_PAYLOADS[0], "Debit": "1.00"}]
        )
        self.assertEqual(rows[0]["Details"], "'" + FORMULA_PAYLOADS[0])

    def test_all_trigger_characters_prefixed(self):
        rows = self._write_read(
            [
                {"Date": "01/01/2024", "Details": p, "Debit": "1.00"}
                for p in FORMULA_PAYLOADS
            ]
        )
        for payload, row in zip(FORMULA_PAYLOADS, rows, strict=True):
            self.assertEqual(row["Details"], "'" + payload)

    def test_numeric_looking_strings_unchanged(self):
        values = ["-12.50", "+5.00", "-1,234.56", "12.50", "-.5"]
        rows = self._write_read(
            [{"Date": "01/01/2024", "Details": "x", "Debit": v} for v in values]
        )
        self.assertEqual([r["Debit"] for r in rows], values)

    def test_plain_text_unchanged(self):
        rows = self._write_read(
            [{"Date": "01/01/2024", "Details": "TESCO STORES", "Debit": ""}]
        )
        self.assertEqual(rows[0]["Details"], "TESCO STORES")
        self.assertEqual(rows[0]["Debit"], "")

    def test_formula_in_numeric_column_is_neutralised(self):
        rows = self._write_read(
            [{"Date": "01/01/2024", "Details": "x", "Debit": "=1+1"}]
        )
        self.assertEqual(rows[0]["Debit"], "'=1+1")

    def test_formula_after_leading_whitespace_is_neutralised(self):
        for payload in [" =1+1", "  @SUM(1)", "\n=1+1", "\x00=1+1"]:
            rows = self._write_read(
                [{"Date": "01/01/2024", "Details": payload, "Debit": ""}]
            )
            self.assertEqual(rows[0]["Details"], "'" + payload)

    def test_formula_after_semicolon_is_neutralised(self):
        rows = self._write_read(
            [
                {
                    "Date": "01/01/2024",
                    "Details": 'Shop;=HYPERLINK("http://evil.example")',
                    "Debit": "",
                }
            ]
        )
        self.assertEqual(rows[0]["Details"], 'Shop;\'=HYPERLINK("http://evil.example")')

    def test_numeric_segment_after_semicolon_unchanged(self):
        rows = self._write_read(
            [{"Date": "01/01/2024", "Details": "REF 12;-5.00", "Debit": ""}]
        )
        self.assertEqual(rows[0]["Details"], "REF 12;-5.00")


@pytest.mark.skipif(not OPENPYXL_AVAILABLE, reason="openpyxl not installed")
class TestExcelFormulaInjection(unittest.TestCase):
    """SEC-1: XLSX text cells starting with '=' are stored as strings, not formulas."""

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "out.xlsx"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_formula_text_not_stored_as_formula(self):
        payload = '=HYPERLINK("http://evil.example","click")'
        ExcelOutputStrategy().write(
            [{"Date": "01/01/2024", "Details": payload, "Debit": "10.00"}],
            self.path,
            ["Date", "Details", "Debit"],
        )
        wb = openpyxl.load_workbook(self.path)
        cell = wb["Transactions"]["B2"]
        self.assertNotEqual(cell.data_type, "f")
        self.assertEqual(cell.value, payload)
        wb.close()

    def test_formula_text_not_stored_as_formula_with_totals(self):
        from bankstatements_core.services.totals_calculator import ColumnTotalsService

        payload = "=1+1"
        rows = [{"Date": "01/01/2024", "Details": payload, "Debit": "10.00"}]
        cols = ["Date", "Details", "Debit"]
        svc = ColumnTotalsService(["debit"])
        totals_row = svc.format_totals_row(svc.calculate(pd.DataFrame(rows)), cols)
        ExcelOutputStrategy().write(
            rows,
            self.path,
            cols,
            include_totals=True,
            totals_columns=["debit"],
            totals_row=totals_row,
        )
        wb = openpyxl.load_workbook(self.path)
        self.assertNotEqual(wb["Transactions"]["B2"].data_type, "f")
        wb.close()

    def test_numeric_and_plain_cells_unchanged(self):
        ExcelOutputStrategy().write(
            [
                {"Date": "01/01/2024", "Details": "-12.50", "Debit": "-12.50"},
                {"Date": "02/01/2024", "Details": "TESCO", "Debit": "3.00"},
            ],
            self.path,
            ["Date", "Details", "Debit"],
        )
        wb = openpyxl.load_workbook(self.path)
        ws = wb["Transactions"]
        self.assertEqual(ws["B2"].value, "-12.50")
        self.assertEqual(ws["B2"].data_type, "s")
        self.assertEqual(ws["C2"].value, -12.5)
        self.assertEqual(ws["B3"].value, "TESCO")
        wb.close()


class TestJSONExtractionWarnings(unittest.TestCase):
    """JSON output writes extraction_warnings as a list, not an escaped string."""

    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "out.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_read(self, rows):
        import json

        JSONOutputStrategy().write(rows, self.path, ["Date", "extraction_warnings"])
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_warnings_string_decoded_to_list(self):
        warning = '[{"code": "MISSING_BALANCE", "message": "m", "page": 1}]'
        rows = self._write_read(
            [{"Date": "01/01/2024", "extraction_warnings": warning}]
        )
        self.assertEqual(
            rows[0]["extraction_warnings"],
            [{"code": "MISSING_BALANCE", "message": "m", "page": 1}],
        )

    def test_empty_warnings_string_becomes_empty_list(self):
        rows = self._write_read([{"Date": "01/01/2024", "extraction_warnings": "[]"}])
        self.assertEqual(rows[0]["extraction_warnings"], [])

    def test_input_rows_not_mutated(self):
        row = {"Date": "01/01/2024", "extraction_warnings": "[]"}
        self._write_read([row])
        self.assertEqual(row["extraction_warnings"], "[]")
