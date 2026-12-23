"""Tests for ProcessorFactory config pass-through."""

from __future__ import annotations

from pathlib import Path

from bankstatements_core.config.app_config import AppConfig
from bankstatements_core.patterns.factories import ProcessorFactory


def _app_config(tmp_path: Path, **overrides) -> AppConfig:
    return AppConfig(
        input_dir=tmp_path / "input",
        output_dir=tmp_path / "output",
        **overrides,
    )


def test_create_from_config_passes_recurring_intelligence_false(tmp_path):
    """RECURRING_INTELLIGENCE=false must reach the expense analysis service."""
    config = _app_config(tmp_path, recurring_intelligence=False)

    processor = ProcessorFactory.create_from_config(config)

    assert processor._expense_analysis_service.recurring_intelligence is False


def test_create_from_config_recurring_intelligence_defaults_true(tmp_path):
    config = _app_config(tmp_path)

    processor = ProcessorFactory.create_from_config(config)

    assert processor._expense_analysis_service.recurring_intelligence is True
