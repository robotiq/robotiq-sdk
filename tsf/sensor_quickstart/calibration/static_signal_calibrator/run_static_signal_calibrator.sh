#!/usr/bin/env bash
# TSF static signal calibrator, Linux. Uses the Python environment the quickstart
# launchers set up (sensor_quickstart/.venvSimpleCheck).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$HERE/../../.venvSimpleCheck/bin/python3"
if [ ! -x "$PY" ]; then
    echo "The quickstart's Python environment is not set up yet."
    echo "Run sensor_quickstart/run_web_viewer.sh once, close it, then run this again."
    exit 1
fi
exec "$PY" "$HERE/static_signal_calibrator.py" "$@"
