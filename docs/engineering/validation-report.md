# Validation Report

Agent 7 (Sonnet requested), independent of the implementer. The orchestrator re-ran the parser-core and parser-cli suites after each batch. Environment: repo `.venv`, Python 3.14, black 26.5.1, bandit 1.9.4.

## Checks: baseline (`main` @ 6c156d2) vs working tree

| Check | Baseline | Now |
|---|---|---|
| parser-core pytest, `--cov-fail-under=91` | 1604 passed, 2 skipped, 94.84% | 1669 passed, 2 skipped, 94.92% |
| parser-cli pytest | 82 passed | 82 passed |
| black / isort / ruff (core + cli) | clean | clean |
| mypy `src --ignore-missing-imports` (CI style) | clean | clean (98 files) |
| mypy pdfplumber stubs (CI step) | not run | clean |
| bandit core + cli | 0 issues | 0 issues |
| pylint R-rules (CI args) | not run | 10.00/10 |
| actionlint, all workflows | not run | exit 0 |
| xenon | NOT RUN (not installed) | NOT RUN |
| integration `test_output_snapshot` | FAIL (environment: 3 local PDFs vs 5 in snapshot) | not run (writes to repo `output/`); replaced by e2e diff below |

The 2 skips: the Revolut sample PDF is absent. No tests were skipped, xfailed or weakened. Every modified assertion maps to an intended behaviour change (digest fields, the `cc_` suffix, and the silent-drop test).

## End-to-end diff (same 3 local PDFs, main vs working tree, outputs in /tmp)

- Both trees: `pdf_count` 3, `pages_read` 8, 96 transactions, 0 duplicates. The working tree adds `pdfs_failed: 0`.
- Intended differences:
  - CC files renamed to `*_cc_<last4>.*`.
  - Digest keys removed from `ibans.json`/`cc.json`.
- Everything else:
  - Bank and CC CSV/JSON: byte-identical.
  - XLSX: identical cell for cell.
  - Duplicates files: identical.
  - Summaries: only `generated_at` differs.
- This local input contains a CC card and a bank IBAN with the same last 4 digits. On `main`, their output names collide (BUG-1 confirmed on real data).

## Synthetic run (same PDF in `a/` and `b/`, truncated PDF and non-PDF in `bad/`)

- `main`: bad files dropped silently; same-named PDFs treated as one and their rows double-counted (135 rows, 0 duplicates).
- Working tree: `bad/junk.pdf` and `bad/trunc.pdf` recorded in `excluded_files.json`, `pdfs_failed=2`. `a/` and `b/` keyed separately: 72 unique, 63 duplicates caught.

## Not exercised end to end (unit tests only)

- NEW-1 Dec/Jan rollover and NEW-2 statement-year months (no local data triggers them).
- SEC-1 CSV `'` prefixing on real data.
- `release.yml` flow (needs a tag run; `load: true` with gha cache untested).

## Versions

All three version files: 0.2.0, matching (bumped after approval).
