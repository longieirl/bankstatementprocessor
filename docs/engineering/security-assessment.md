# Security Assessment

Scope: `packages/parser-core`, `packages/parser-cli`, Dockerfile, `entrypoint.sh`, `.github/workflows/`. Baseline `main` @ 6c156d2. Auditor: Agent 2 (Opus requested). Verdicts: Agent 5 (Opus 5.5 reported).

## Summary

No critical or high findings. Tool is local and offline: it reads PDFs from `input/` and writes files to `output/`. It has no network service, no auth and no database. Main risks: content in output files (formula injection, IBAN digests) and the CI/release supply chain.

## Findings and outcome

| ID | Verdict / sev | Outcome |
|---|---|---|
| SEC-1 Formula injection in CSV/XLSX | CONFIRMED MEDIUM | FIXED. CSV: text cells starting with `= + - @ TAB CR` get a `'` prefix, but numeric-looking text (`-12.50`, `+5`, `1,234.00`) is left alone. XLSX: formula-typed cells are forced to string. |
| SEC-2 `dependabot-auto-merge.yml` uses `pull_request_target` + token | CONDITIONAL LOW | Not changed. `dependabot/fetch-metadata` checks the PR author and signature; hardening is defence in depth only. |
| SEC-3 Mutable action refs (`trivy-action@master` in job with `packages: write`; `pypi-publish@release/v1`) | CONFIRMED MEDIUM | FIXED. Both pinned to commit SHAs (trivy v0.36.0, pypi-publish v1.14.3). |
| NEW-4 Image pushed to GHCR before Trivy gate | CONFIRMED MEDIUM | FIXED (partial). Build amd64 locally, scan with CRITICAL/HIGH exit 1, then push multi-arch. Residual: arm64 not scanned; pushed amd64 is a cache rebuild, not the exact scanned artifact. |
| NEW-5 bandit `\|\| true` in CI | CONFIRMED LOW | FIXED. Bandit findings now fail CI. Current result: 0 issues. |
| SEC-4 Unsalted SHA-256 IBAN/card digest in `ibans.json`/`cc.json` | CONFIRMED LOW-MED | FIXED. Digests removed (written, never read). Entries are now `{pdf_filename, iban_masked}` / `{pdf_filename, card_masked}`. |
| SEC-5 Raw IBAN at DEBUG, card at INFO | CONDITIONAL LOW | Not changed. Needs approval (sensitive data logging). Recommend masking in a follow-up. |
| SEC-6 No PDF size/page/time limits | CONDITIONAL LOW | Not changed. Relevant only to untrusted PDFs. |
| SEC-7 Unquoted `${CMD_ARGS}` in `entrypoint.sh` | INFO | Not changed. Not injection; filenames with spaces break. |
| SEC-8 Unpinned base image, no lockfile, runtime 3.15 vs tested 3.11-3.13 | LOW | Not changed. Needs approval (base image). |
| SEC-9 Outputs written 0644 | INFO | Not changed. Needs approval (sensitive data handling). |

## Residual risk

- The release workflow change has passed actionlint but has not run in CI. Watch the first tag release.
- pip-audit audited `requirements/base.txt`, not the installed package set. Fixed: CI now audits the installed environment (`--skip-editable`).
- The SEC-5 and SEC-9 items keep personal financial data in logs and world-readable files on shared machines.
