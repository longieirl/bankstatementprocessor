# bankstatements-cli

[![CI](https://github.com/longieirl/bankstatementprocessor/actions/workflows/ci.yml/badge.svg)](https://github.com/longieirl/bankstatementprocessor/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/bankstatements-cli)](https://pypi.org/project/bankstatements-cli/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

CLI for parsing PDF bank statements into structured CSV, JSON, and Excel — locally, with no cloud services.

Built on [`bankstatements-core`](https://pypi.org/project/bankstatements-core/).

---

## Installation

`bankstatements-cli` is not published to PyPI. Install it from a clone of this repo (`bankstatements-core` is pulled from PyPI):

```bash
git clone https://github.com/longieirl/bankstatementprocessor.git
pip install ./bankstatementprocessor/packages/parser-cli
```

## Quick Start

```bash
# Place PDF statements in ./input, then run from the folder that contains it
bankstatements

# Choose output formats (results go to ./output)
OUTPUT_FORMATS=csv,json,excel bankstatements
```

## Features

- Parse PDF bank statements from AIB Ireland, Revolut, and more
- Export to CSV, JSON, and Excel
- Batch processing with recursive directory scanning
- SHA-256 duplicate detection
- Transaction type classification (income, expense, refund, transfer, cash_withdrawal, cash_deposit)
- Monthly summaries and expense analysis
- IBAN extraction and grouping
- GDPR-compliant local processing — no data leaves your machine

## Supported Banks

| Bank | Template |
|---|---|
| AIB Ireland | `aib_ireland.json` |
| Revolut | `revolut.json` |
| Generic fallback | `default.json` |

## Documentation

Full documentation and source: [github.com/longieirl/bankstatementprocessor](https://github.com/longieirl/bankstatementprocessor)
