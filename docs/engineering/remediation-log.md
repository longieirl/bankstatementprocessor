# Remediation Log

Branch `docs/engineering-assessment` from `main` @ 6c156d2. Uncommitted. Implemented by Agent 6 (Sonnet requested). Batch A approved by user; Batch B approved per recommendation (BUG-11 deferred). Paths relative to `packages/parser-core/src/bankstatements_core/` unless stated.

## Batch A: functional, data integrity, CI security

### BUG-2 Leap-day yearless dates
- **What:** In `services/date_parser.py`, the yearless placeholder year changed from 1900 to 2000 (a leap year). `replace(year=hint_year)` now returns None on ValueError.
- **Why / root cause:** 1900 is not a leap year, so `29 Feb` failed to parse, sorted as 1970, and could abort the run via YearFilterError.
- **Alternatives:** Parse the month and day by hand. Rejected: more code for the same result.
- **Risk:** Low.
- **Validation:** `TestYearlessLeapDay`, sort test.

### NEW-2 Statement year ignored in summaries
- **What:** New `DateParserService.parse_transaction_date_with_statement_year`, used in `monthly_summary._group_by_month` and `expense_analysis._tx_date` (5 call sites).
- **Why:** Yearless rows landed in Month `Unknown` even though the statement year was known.
- **Risk:** Low.
- **Validation:** `TestMonthlySummaryYearlessDates`, `TestYearlessDatesWithStatementYear`.

### NEW-1 Dec/Jan rollover on CC statements
- **What:** `page_header_analyser.extract_statement_due_month`. `RowPostProcessor(statement_due_month=...)` gives a row `statement_year - 1` when the row month is more than 2 months after the due month. Wired in `pdf_extractor.py`.
- **Why:** On a January-due statement, December rows were dated in the wrong year.
- **Alternatives:** Use the statement period dates. Not available consistently across templates.
- **Risk:** Medium. This is a heuristic: on a January-due statement, a yearless April row would also roll back a year. `ExtractionResult.statement_year` still holds the due-date year.
- **Validation:** `TestExtractStatementDueMonth`, `TestStatementYearRollover`, wiring test. Not exercised by local PDFs.

### ARCH-1, ARCH-2
See `architecture-assessment.md`. Validation: `tests/patterns/test_processor_factory.py`, `tests/test_processor_refactored_methods.py`.

### BUG-4 NaN/Infinity amounts
- **What:** The `_finite_decimal` helper in `domain/currency.py` maps non-finite values to None. Applied in `Transaction.get_amount/get_balance`, `monthly_summary._parse_amount` and `expense_analysis._get_transaction_amount`.
- **Why:** NaN raised an error; Infinity produced invalid JSON.
- **Risk:** Low.

### BUG-7 Silent PDF failures
- **What:** Failed and 0-page PDFs are now recorded in `excluded_files.json` with the reason `Failed to process PDF: ...`. The run counts `failed_pdf_count`, the summary has `pdfs_failed`, and the facade returns exit code 5 when `pdfs_extracted == 0 and pdfs_failed > 0`. The `process_all_pdfs` 3-tuple is unchanged.
- **Why:** Before this, broken PDFs disappeared with exit code 0.
- **Risk:** Medium. Scripts that relied on exit 0 will now see 5. Page-level pdfminer errors after a successful open are still not caught.
- **Test change:** `test_excluded_files_logging_with_exception` used to assert the buggy silent drop. It now asserts the file is recorded.

### SEC-3, NEW-4, NEW-5 (workflows)
- **What:**
  - Pinned `trivy-action` to SHA `ed142fd...` (v0.36.0) and `gh-action-pypi-publish` to `7245906...` (v1.14.3).
  - `release.yml` now runs: load amd64, then Trivy gate, then reports (`if: always()`), then multi-arch push, then verify.
  - Removed `|| true` from both bandit steps in `ci.yml`.
- **Why:** A mutable ref was used in a job with write permissions; the image was pushed before the scan; bandit could never fail CI.
- **Risk:** Medium. The release flow has not run yet. arm64 is not scanned. A core bandit failure now skips the later CI steps.

## Batch B: output contract

### SEC-1 Formula injection
- **What:**
  - In `patterns/strategies.py`, CSV output goes through `data.map(_neutralise_formula)`.
  - XLSX output goes through `_force_text_cells(writer)`.
- **Risk:** Low. Descriptions starting with `-` now gain a leading `'` in the CSV. `_force_text_cells` touches openpyxl cell internals.
- **Validation:** 8 tests.

### SEC-4 Digest removal
- **What:** Removed `hashlib`, `iban_digest` and `card_digest`.
- **Risk:** Low. Anyone reading the removed fields breaks. `CHANGELOG.md` line 36 still mentions `card_digest`.

### BUG-1 Bank/CC filename collision
- **What:** In `processor.py`, the CC group suffix is now `cc_<last4>`.
- **Risk:** Low. CC output filenames change.
- **Test change:** `test_cc_output_formats` now expects `cc_1234`. New `tests/test_output_naming.py`.

### NEW-3 Same-named PDFs in subfolders
- **What:**
  - New `pdf_key(pdf, input_dir)` in `services/pdf_discovery.py` returns the POSIX path relative to `input/`, falling back to the bare name. It is used for the `ibans.json`, `cc.json` and `excluded_files.json` keys, and for grouping.
  - `_apply_pdf_key` rewrites `tx.filename` for subfolder PDFs only.
  - Docs updated: `README.md`, `docs/QUICK_START.md`.
- **Risk:** Low. Flat layouts are unchanged.

### ARCH-3 Unused dependencies
- **What:** Removed `pypdf`, `python-dotenv`, `tabulate` and `types-tabulate`.
- **Follow-up (approved):** NOTICE entries removed and renumbered. `ci.yml` pip-audit now runs `pip-audit --skip-editable` against the installed environment. This also audits CI tool packages (bandit, xenon, pip), which may surface new findings.

## Release prep (approved)
- Version 0.1.10 to 0.2.0 in all three version files, `AGENTS.md` and the README tag table.
- `CHANGELOG.md` 0.2.0 entry. The historical `card_digest` mention in the Unreleased section is left as written.

## Deferred
BUG-11 (accounts with the same last 4 digits are merged). This needs a naming design decision.
