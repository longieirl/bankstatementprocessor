# Findings Register

Baseline: `main` @ 6c156d2. Status: **adversarial review done, Batch A and B remediated, validated (uncommitted, branch `docs/engineering-assessment`)**. The Agent 2/3/4 tables are the raw claims; the Agent 5 table is the verdict. Paths are relative to `packages/parser-core/src/bankstatements_core/` unless stated.

## Baseline (Agent 7, `.venv`, Python 3.14.10, black 26.5.1)

| Check | Result |
|---|---|
| parser-core pytest + coverage | PASS: 1604 passed, 2 skipped, coverage 94.84% (gate 91%) |
| parser-cli pytest | PASS: 82 passed |
| integration (`-m integration`) | FAIL, environment: gitignored `input/` holds 3 local PDFs, snapshot recorded from a different set (pdf_count 5 vs 3). Not a code regression. |
| black / isort / ruff (core + cli) | PASS |
| mypy from repo root | FAIL, config artifact (pandas stubs missing) |
| mypy from `packages/parser-core` (as CI) | PASS |
| bandit | PASS, 0 issues |
| xenon | NOT RUN (not installed in `.venv`) |

## Security (Agent 2, Opus requested). No critical or high.

| ID | Sev | Title | Where | Status |
|---|---|---|---|---|
| SEC-1 | MEDIUM | CSV/XLSX formula injection (cell values starting `= + - @` unescaped) | `patterns/strategies.py:298,357-359` | unverified, not executed |
| SEC-2 | MEDIUM | `dependabot-auto-merge.yml` gates on `github.actor` under `pull_request_target` with `DEPENDABOT_APPROVE_TOKEN` | `.github/workflows/dependabot-auto-merge.yml` | unverified |
| SEC-3 | MEDIUM | `aquasecurity/trivy-action@master` (`release.yml:116,125`); `pypa/gh-action-pypi-publish@release/v1` with `id-token: write` (`release-core.yml:120`) | workflows | unverified |
| SEC-4 | LOW-MED | Unsalted SHA-256 IBAN digest in `ibans.json` is brute-forceable | `services/pdf_processing_orchestrator.py:244-246` | unverified. Needs user approval (sensitive data handling) |
| SEC-5 | LOW | Raw IBAN logged at DEBUG, card number at INFO | `iban_detector.py:68`, `card_number_detector.py:98-104` | unverified |
| SEC-6 | LOW | No PDF page/size/timeout limits | extraction | unverified |
| SEC-7 | LOW/INFO | Unquoted `${CMD_ARGS}` | `entrypoint.sh:15-30` | unverified |
| SEC-8 | LOW | Unpinned base image, no lockfile | Dockerfile, deps | unverified |
| SEC-9 | LOW/INFO | Output files written with default permissions | output writers | unverified |

## Bugs (Agent 3, Sonnet requested)

| ID | Sev | Title | Where | Agent claim |
|---|---|---|---|---|
| BUG-1 | HIGH | Bank and card output files collide when 4-char suffix matches; one silently overwrites the other | `processor.py:405-430`, `services/output_orchestrator.py` | reproduced |
| BUG-2 | HIGH | `try_resolve_year("29 Feb", hint_year=2024)` returns None; yearless parser uses 1900, partial parser uses 2023 | `date_parser.py` | reproduced |
| BUG-3 | HIGH | Amount parsing wrong for `1.234,56`, NaN, Infinity, `1e5`; DR/CR dropped; `to_float` vs `Transaction.get_amount` disagree on `(12.50)` | `domain/currency.py`, `domain/models/transaction.py` | reproduced |
| BUG-4 | MED | NaN/Infinity amount crashes monthly summary or writes invalid JSON | `services/monthly_summary.py` | reproduced |
| BUG-5 | MED | `excluded_files.json` accumulates duplicates; corrupt file raises `JSONDecodeError` | | reproduced |
| BUG-6 | MED | `CreditCardDuplicateStrategy` keys on date/type/amount only | `patterns/strategies.py` | reproduced |
| BUG-7 | MED | Failed/0-page PDFs dropped silently, not in `excluded_files.json`, CLI exits 0 | `services/pdf_processing_orchestrator.py` | partly |
| BUG-8 | LOW-MED | Non-atomic output writes | | code reading |
| BUG-9 | LOW | Malformed CSV totals row | | code reading |
| BUG-10 | LOW | Short-value masking leaks the value (`x[:4]+'*'*(len-8)+x[-4:]`) | | code reading |
| BUG-11 | LOW | Grouping merges accounts sharing a 4-char suffix | | code reading |
| BUG-12 | LOW | Unparseable dates sort as 1970 | | code reading |

Test gaps: leap day, NaN/Infinity, European amounts, pdfminer exceptions, suffix collision. Assert-nothing tests: `tests/test_utils.py:139,150`, `tests/domain/test_extraction_result.py:15,18,21`, `tests/services/test_processing_activity_log.py:239`.
Not reviewed by Agent 3: `row_post_processor`, `row_classifiers`, `row_merger`, `expense_analysis`, `transfer_detection`, `data_retention`, `templates/*`, `config/*`.

## Architecture (Agent 4, Opus requested)

| ID | Class | Title | Where | Agent claim |
|---|---|---|---|---|
| ARCH-1 | defect | `RECURRING_INTELLIGENCE=false` ignored on CLI/Docker path; factory does not pass the field | `patterns/factories.py:45-124`, `config/processor_config.py:58` | reproduced |
| ARCH-2 | defect | `BankStatementProcessor.set_duplicate_strategy()` has no effect on the live detector | `processor.py:281-288`, `tests/test_processor_refactored_methods.py:401` | reproduced |
| ARCH-3 | debt | `pypdf`, `python-dotenv`, `tabulate` declared but never imported; `requirements/base.txt` minimums differ from `pyproject.toml` (pypdf, pandas); pip-audit audits `base.txt` not what ships | `packages/parser-core/pyproject.toml:21-31`, `requirements/base.txt`, `ci.yml:212` | static |
| ARCH-4 | defer | Duplicated header-check block | `extraction/pdf_extractor.py:260-280,312-332` | static |
| ARCH-5 | defer | Services wired in 3-4 places; `ServiceRegistry._context` unused; template classification path unreachable in production | `processor.py`, `builders/processor_builder.py`, `services/service_registry.py`, `patterns/factories.py` | static |
| ARCH-6 | defer | No import layering enforced; AGENTS.md claims circular-import ban that `test_architecture.py` does not implement; 59 inline imports | `tests/test_architecture.py` | static |
| ARCH-7 | info | Compat shims (`pdf_table_extractor.py`, `processor.py` wrappers) still used by tests | | static |
| ARCH-8 | info | Stale docs (`docs/architecture.md`, AGENTS.md), parser-cli `bankstatements-core>=0.1.3`, leftover `requirements/paid.txt`, `packages/parser-free/` egg-info | | static |
| ARCH-9 | info | Large modules / branchy functions; Xenon gate already passes | | static |

## Discovery leads not yet owned by a finding

- Dockerfile `python:3.15-slim` vs pyproject classifiers 3.11-3.13 (overlaps SEC-8).
- `output_formats` dataclass default `["csv","json","excel"]` vs `from_env` default `["csv"]`.
- `--config` CLI flag unused; `_validate_paths` is a no-op `pass`.
- PDF loop catches only `(OSError, ValueError, AttributeError, KeyError)` (overlaps BUG-7).
- `.env.remote`: `git ls-files` shows only `.env.example` tracked. Not a leak.
- CI installs `black` unpinned for parser-cli lint (known skew risk).

## Adversarial result (Agent 5, Opus 5.5 reported)

Orchestrator re-ran Agent 5 repro scripts for BUG-2, BUG-4, NEW-2, ARCH-1, ARCH-2, SEC-1 and read the code for NEW-4, NEW-5, ARCH-1: outputs match.

| ID | Verdict | Final sev | Approval needed | Note |
|---|---|---|---|---|
| SEC-1 | CONFIRMED | MEDIUM | yes (output content) | XLSX stores `=HYPERLINK(...)` as live formula (data_type `f`); CSV raw |
| SEC-2 | CONDITIONAL | LOW | yes (workflow) | fetch-metadata verifies Dependabot author + signature; defence in depth only |
| SEC-3 | CONFIRMED | MEDIUM | yes (workflow) | `trivy-action@master` in job holding `packages: write`; pypi-publish ref is LOW |
| SEC-4 | CONFIRMED | LOW-MED | yes (sensitive data) | digest written, never read |
| SEC-5 | CONDITIONAL | LOW | yes (sensitive data) | DEBUG only; card text already masked in PDF |
| SEC-6 | CONDITIONAL | LOW | no | only for untrusted PDFs |
| SEC-7 | CONFIRMED (not injection) | INFO | yes (Docker) | filenames with spaces break |
| SEC-8 | CONFIRMED | LOW | yes (base image) | runtime 3.15 untested; CI tests 3.11-3.13 |
| SEC-9 | CONFIRMED | INFO | yes (sensitive data) | 0644 outputs |
| BUG-1 | CONFIRMED | MEDIUM | yes (output naming) | likelier via CC `unknown` group writing `bank_statements_unknown.*` |
| BUG-2 | CONFIRMED | MEDIUM | no | `'29 Feb'` hint 2024 gives None, sorts 1970; YearFilterError aborts run |
| BUG-3 | CONDITIONAL | LOW | no | no bundled template uses these formats |
| BUG-4 | CONFIRMED | LOW | no | Infinity writes invalid JSON; NaN raises |
| BUG-5 | REJECTED (mostly) | INFO | no | append path practically unreachable |
| BUG-6 | REJECTED | INFO | no | strategy never wired; intentional per docstring |
| BUG-7 | CONFIRMED | MEDIUM | mention (exit code) | invalid PDFs: exit 0, no exclusion entry |
| BUG-8 | CONFIRMED | LOW | no | truncating writes |
| BUG-9 | REJECTED | INFO | no | totals row is valid CSV |
| BUG-10 | REJECTED | INFO | no | inputs never short |
| BUG-11 | CONFIRMED | LOW | yes (output naming) | last-4 grouping merges accounts |
| BUG-12 | REJECTED | INFO | no | documented intent |
| ARCH-1 | CONFIRMED | MEDIUM | no | factory omits `recurring_intelligence` |
| ARCH-2 | CONFIRMED | LOW | no | fix (keep API), not deprecate |
| ARCH-3 | CONFIRMED | LOW | yes (package metadata) | no imports of pypdf/dotenv/tabulate in tracked files |
| NEW-1 | CONFIRMED | MEDIUM | no | no Dec/Jan year rollover for CC statements |
| NEW-2 | CONFIRMED | MEDIUM | no | monthly_summary/expense_analysis drop statement_year hint; yearless rows land in Month `Unknown` |
| NEW-3 | CONDITIONAL | MEDIUM | yes (output content) | same-named PDFs in subfolders collide on `pdf.name` key |
| NEW-4 | CONFIRMED | MEDIUM | yes (workflow) | image pushed before Trivy gate |
| NEW-5 | CONFIRMED | LOW | yes (workflow) | bandit `|| true` in ci.yml:206,209 |
| NEW-6 | CONFIRMED | INFO | no | `--config` unused, `_validate_paths` no-op, output_formats default mismatch |

## Remediation / validation

Details per change: `remediation-log.md`. Evidence: `validation-report.md`.

| ID | Status | Batch | Validation evidence |
|---|---|---|---|
| BUG-2 | FIXED | A | `TestYearlessLeapDay`, `test_yearless_leap_day_sorts_by_real_date` |
| NEW-2 | FIXED | A | `TestMonthlySummaryYearlessDates`, `TestYearlessDatesWithStatementYear` |
| NEW-1 | FIXED (heuristic) | A | `TestExtractStatementDueMonth`, `TestStatementYearRollover`, extractor wiring test |
| ARCH-1 | FIXED | A | `tests/patterns/test_processor_factory.py` |
| ARCH-2 | FIXED | A | `tests/test_processor_refactored_methods.py` |
| BUG-4 | FIXED | A | non-finite Decimal tests in currency, transaction, monthly summary, expense analysis |
| BUG-7 | FIXED | A | `test_excluded_files_logging.py` (updated), facade exit-code test, synthetic run: 2 bad PDFs recorded, `pdfs_failed=2` |
| SEC-3 | FIXED | A | actionlint exit 0; no mutable `@master/@main/@release/` refs |
| NEW-4 | FIXED (partial) | A | actionlint; scan precedes push. arm64 not scanned. Release run not executed |
| NEW-5 | FIXED | A | bandit 0 issues core + cli with CI args |
| SEC-1 | FIXED | B | `TestCSVFormulaInjection` (5), `TestExcelFormulaInjection` (3) |
| SEC-4 | FIXED | B | `test_ibans_persistence.py`; e2e: no digest keys |
| BUG-1 | FIXED | B | `test_output_naming.py`, `test_cc_output_formats`; e2e: `bank_statements_cc_<last4>.*` |
| NEW-3 | FIXED | B | synthetic run: `a/` and `b/` keyed separately, 63 duplicates now caught |
| ARCH-3 | FIXED | B | suite passes with removed deps blocked; NOTICE refreshed; pip-audit audits installed environment |
| BUG-11 | DEFERRED | - | needs output-naming design decision |
| SEC-2, SEC-5..9, BUG-3, BUG-8, ARCH-4..9, NEW-6 | NOT ACTIONED | - | low/info or needs approval; see `security-assessment.md`, `architecture-assessment.md` |
| BUG-5, BUG-6, BUG-9, BUG-10, BUG-12 | REJECTED | - | no change |
