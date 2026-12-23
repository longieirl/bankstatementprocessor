# Architecture Assessment

Reviewer: Agent 4 (Opus requested). Verdicts: Agent 5. Baseline `main` @ 6c156d2.

## Overall

Sound layered design: CLI calls `ProcessingFacade`, which calls `processor.run()`, then `PDFProcessingOrchestrator`, then extraction, then grouping, then `OutputOrchestrator`. Services pass typed `list[Transaction]` and convert to dicts only at the output boundary. Coverage 94.8%, pylint R-rules 10.00, Xenon gate passes in CI. Two real wiring defects were found and fixed; the rest is debt that does not justify restructuring now.

## Defects (fixed)

| ID | Issue | Fix |
|---|---|---|
| ARCH-1 | `RECURRING_INTELLIGENCE=false` ignored on CLI/Docker path: factory did not pass the config field | `patterns/factories.py` passes `recurring_intelligence=config.recurring_intelligence` |
| ARCH-2 | `set_duplicate_strategy()` did not reach the live detector | Rebuilds `DuplicateDetectionService(strategy)` and installs it via new `ServiceRegistry.set_duplicate_detector()` |
| ARCH-3 | `pypdf`, `python-dotenv`, `tabulate` (+ `types-tabulate`) declared, never imported | Removed from `pyproject.toml` and `requirements/*.txt`. Suite passes with them blocked |

## Deferred (no change; approval needed for restructuring)

| ID | Issue | Recommendation |
|---|---|---|
| ARCH-4 | Duplicated header-check block in `extraction/pdf_extractor.py` | Extract helper when next touched |
| ARCH-5 | Services wired in 3-4 places; `ServiceRegistry._context` unused; template classification path unreachable | Make `ServiceRegistry.from_config` the only wiring point |
| ARCH-6 | AGENTS.md says circular imports are banned; `test_architecture.py` does not check it; 59 inline imports | Add an import-linter contract, or fix the doc |
| ARCH-7 | Compat shims (`pdf_table_extractor.py`, processor wrappers) used by tests | Migrate tests, then remove |
| ARCH-8 | Stale docs, parser-cli pins `bankstatements-core>=0.1.3`, leftover `requirements/paid.txt`, `packages/parser-free/` egg-info | Cleanup PR |
| ARCH-9 | Large, branchy modules | Within gates; monitor |
| NEW-6 | `--config` CLI flag unused, `_validate_paths` is a no-op, `output_formats` default differs between dataclass and `from_env` | Remove or implement the flag; align defaults |

## Output contract changes made in this work

- CC output files are now `*_cc_<last4>.*` (BUG-1) so they cannot overwrite bank files.
- `ibans.json`/`cc.json` have no digest fields (SEC-4).
- PDFs are keyed by path relative to `input/` (NEW-3). Flat layouts are unchanged; subfolder PDFs show `subdir/name.pdf` in the `Filename` column.
- Summary dict has a new `pdfs_failed` key; the CLI exits 5 when every PDF failed (BUG-7).

These are user-visible. A minor version bump (0.2.0) is recommended.
