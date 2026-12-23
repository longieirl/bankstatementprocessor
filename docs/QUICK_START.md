# Quick Start

Turn PDF bank and credit-card statements into CSV, JSON, and Excel. Pick one route.

| Route | Needs | Best for |
|---|---|---|
| [Docker, no clone](#route-1-docker-no-clone) | Docker | Just processing statements |
| [Python, from a clone](#route-2-python-from-a-clone) | Python 3.12+ | Running without Docker |
| [Docker, from source](#route-3-docker-from-source) | Docker, git | Trying local code changes |

All routes read PDFs from `input/` and write results to `output/`.

---

## Route 1: Docker, no clone

```bash
mkdir -p input output && cp ~/Downloads/*.pdf input/

docker run --rm --network none \
  -v "$PWD/input:/app/input:ro" \
  -v "$PWD/output:/app/output" \
  -e EXIT_AFTER_PROCESSING=true \
  -e OUTPUT_FORMATS=csv,json,excel \
  ghcr.io/longieirl/bankstatements:latest

ls output/
```

`--network none` keeps processing fully offline.

## Route 2: Python from a clone

`bankstatements-cli` is not published to PyPI. Install it from this repo. The `bankstatements-core` dependency is pulled from PyPI.

```bash
git clone https://github.com/longieirl/bankstatementprocessor.git
cd bankstatementprocessor

python -m venv .venv && source .venv/bin/activate
pip install ./packages/parser-cli

mkdir -p input && cp ~/Downloads/*.pdf input/
OUTPUT_FORMATS=csv,json,excel bankstatements
```

The command reads `./input` and writes `./output` and `./logs` relative to the current directory. There are no `--input`/`--output` flags; configure it with environment variables or a `.env` file (see [Configuration](#configuration)).

Check the install with `bankstatements --version`.

## Route 3: Docker, from source

```bash
git clone https://github.com/longieirl/bankstatementprocessor.git
cd bankstatementprocessor

mkdir -p input && cp ~/Downloads/*.pdf input/
docker-compose up --build
```

`make docker-local` does the same but first copies `.env.local` to `.env`, so create `.env.local` (start from `.env.example`) before using it.

---

## Output

Files appear in `output/`:

- `bank_statements_<IBAN-last-4>.csv` (plus `.json` / `.xlsx` if requested)
- `duplicates_<IBAN-last-4>.json`
- Credit cards use a `cc_` prefix: `bank_statements_cc_<card-last-4>.csv`, `duplicates_cc_<card-last-4>.json`
- `ibans.json` (bank statements) and `cc.json` (credit cards), keyed by each PDF's path relative to `input/`
- `excluded_files.json`: PDFs where no IBAN or card number was found on page 1

## Configuration

Everything is an environment variable. Common ones:

```bash
OUTPUT_FORMATS=csv,json,excel   # default csv,json
PROJECT_ROOT=/data/bank-app     # input/, output/, logs/ live under here
EXIT_AFTER_PROCESSING=false     # Docker: keep running and wait for more PDFs
```

Full list: [CONFIGURATION.md](CONFIGURATION.md) and [REFERENCE.md](REFERENCE.md). Bank layouts: [TEMPLATES.md](TEMPLATES.md) and [CUSTOM_TEMPLATES.md](CUSTOM_TEMPLATES.md).

## Troubleshooting

**No PDFs found.** Check `ls -la input/` and that files end in `.pdf`.

**Permission errors (Docker).** `chmod -R 755 input output`.

**PDF listed in `excluded_files.json`.** No IBAN or card number on page 1, or no matching template. See [CUSTOM_TEMPLATES.md](CUSTOM_TEMPLATES.md).

**Reprocess from scratch.** `rm -rf output/*` and run again.
