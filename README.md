# Bank Statement Processor

[![CI](https://github.com/longieirl/bankstatementprocessor/actions/workflows/ci.yml/badge.svg)](https://github.com/longieirl/bankstatementprocessor/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/ghcr.io-bankstatements-blue?logo=docker)](https://github.com/longieirl/bankstatementprocessor/pkgs/container/bankstatements)

> Parse PDF bank statements into structured CSV, JSON, and Excel — locally, with no cloud services.

**Lead Maintainer:** [J Long](https://github.com/longieirl)

---

## Quick Start

Turn a folder of PDF statements into CSV, JSON, and Excel in three steps. No clone and no Python setup needed, only [Docker](https://docs.docker.com/get-docker/).

```bash
# 1. Put your PDF statements in a folder (bank and credit card statements both work)
mkdir -p input output && cp ~/Downloads/*.pdf input/

# 2. Run the processor (--network none keeps it fully offline)
docker run --rm --network none \
  -v "$PWD/input:/app/input:ro" \
  -v "$PWD/output:/app/output" \
  -e OUTPUT_FORMATS=csv,json,excel \
  ghcr.io/longieirl/bankstatements:latest

# 3. Collect the results
ls output/
```

The container processes every PDF in `input/` and exits. Without `OUTPUT_FORMATS` you get CSV only.

On Linux, if `output/` is not writable, add `--user "$(id -u):$(id -g)"` to the `docker run` line (the image runs as uid 1000 by default).

Results land in `output/` (for example `bank_statements_<last4-of-IBAN>.csv`, plus `.json` and `.xlsx`; credit cards use `bank_statements_cc_<last4-of-card>.csv`). Alongside them, `ibans.json` and `cc.json` list each PDF with its masked IBAN or card number, and `excluded_files.json` lists PDFs that were skipped or could not be read. JSON rows also carry diagnostic fields, explained in [docs/OUTPUT_FORMATS_USAGE.md](docs/OUTPUT_FORMATS_USAGE.md#diagnostic-fields). Your PDFs never leave your machine.

Upgrading from 0.1.x? Output names and JSON fields changed in 0.2.0. See [CHANGELOG.md](CHANGELOG.md).

**Options:** set `-e FILTER_YEAR=2025` (or a range like `2024-2026`) to restrict output to specific years. All settings are environment variables, listed in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

**Image tags** ([`ghcr.io/longieirl/bankstatements`](https://github.com/longieirl/bankstatementprocessor/pkgs/container/bankstatements)):

| Tag | Description |
|---|---|
| `latest` | Most recent release |
| `0.2.0` | Exact version |
| `0.2` | Latest patch of minor |
| `0` | Latest minor of major |

**Exit codes:** `0` success (including partial success), `1` configuration error, `2` file not found, `3` permission denied, `4` unexpected error, `5` every PDF failed to process, `130` interrupted.

**Prefer Python over Docker?** See [docs/QUICK_START.md](docs/QUICK_START.md) for the pip route and troubleshooting.

---

## Features

- PDF extraction with configurable table boundaries
- CSV, JSON, and Excel export, with spreadsheet formula injection protection
- Batch processing with recursive directory scanning
- SHA-256 duplicate detection
- Transaction type classification (income, expense, refund, transfer, cash_withdrawal, cash_deposit)
- Monthly transaction summaries and expense analysis
- IBAN extraction and grouping
- Credit card statement support
- GDPR-compliant local processing — no data leaves your machine
- Template-based statement detection (AIB Ireland, Revolut, and more)

---

## Supported Banks

| Bank | Template |
|---|---|
| AIB Ireland | `aib_ireland.json` |
| Revolut | `revolut.json` |
| Generic fallback | `default.json` |

Custom templates can be added — see [docs/CUSTOM_TEMPLATES.md](docs/CUSTOM_TEMPLATES.md).

---

## Packages

| Package | Published | Description |
|---|---|---|
| `packages/parser-core/` | PyPI: `bankstatements-core` | Shared parsing library — PDF extraction, services, templates |
| `packages/parser-cli/` | Install from this repo | CLI (`bankstatements` command) — thin wrapper around `bankstatements-core` |

---

## Repository Structure

```
bankstatementprocessor/
├── packages/
│   ├── parser-core/          bankstatements-core (library: extraction, services, templates)
│   └── parser-cli/           bankstatements-cli (the `bankstatements` command)
├── templates/                built-in bank template JSON files
├── custom_templates/         your own bank templates (see docs/CUSTOM_TEMPLATES.md)
├── docs/                     user and developer documentation
├── Dockerfile                image build (published to ghcr.io/longieirl/bankstatements)
├── docker-compose.yml        run from source: `docker-compose up --build`
├── Makefile                  `make help` lists build, test, and Docker targets
└── .env.example              every setting, with defaults
```

Maintainer tooling (`scripts/`, `.github/`, `requirements/`, `stubs/`) and AI-agent files (`AGENTS.md`, `CLAUDE.md`, `skills/`) are not needed to run the tool.

---

## Development

**Setup:**

```bash
# Install parser-core in editable mode
pip install -e "packages/parser-core[dev,test]"

# Install parser-cli in editable mode (depends on parser-core)
pip install -e "packages/parser-cli[test]"
```

**Common commands:**

```bash
# Run parser-core tests (from repo root)
pytest packages/parser-core/tests/ --cov=bankstatements_core --cov-fail-under=91

# Run parser-cli tests (from repo root)
pytest packages/parser-cli/tests/

# Format + lint (CI runs all four)
black packages/parser-core/src packages/parser-core/tests
isort packages/parser-core/src packages/parser-core/tests
ruff check packages/parser-core/src packages/parser-core/tests
mypy packages/parser-core/src
```

**Build and run from source with Docker:**

```bash
git clone https://github.com/longieirl/bankstatementprocessor.git
cd bankstatementprocessor
mkdir -p input && cp ~/Downloads/*.pdf input/

docker-compose up --build                                 # CSV and JSON
OUTPUT_FORMATS=csv,json,excel docker-compose up --build   # add Excel
```

Results are written to `./output/`.

**Validate a change end to end:** `make docker-validate` runs the unit tests in a clean container, builds the image, and processes `input/` with it.

**Coverage requirement:** 91% minimum on `bankstatements-core`.

---

## Contributing

Contributions are welcome!

1. Fork the repository
2. Create a branch: `git checkout -b feat/my-feature`
3. Make changes and add tests (91%+ coverage required)
4. Submit a PR — CI must pass (lint, tests, boundary check)

See [CONTRIBUTING.md](CONTRIBUTING.md) for full details.

---

## License

**Apache License 2.0** — free for commercial use with modifications allowed.

See [LICENSE](LICENSE) and [NOTICE](NOTICE).
