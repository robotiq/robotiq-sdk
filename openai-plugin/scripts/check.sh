#!/usr/bin/env bash
# Copyright (c) 2026 Robotiq, Inc.
#
# Licensed under the BSD-3-Clause license; see LICENSE for details.

set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3}

"$PYTHON" -m ruff check .
"$PYTHON" -m ruff format --check .
"$PYTHON" -m mypy --strict scripts tests
"$PYTHON" -m unittest discover -s tests
"$PYTHON" scripts/check.py "$@"
