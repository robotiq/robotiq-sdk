#!/usr/bin/env bash
# TSF static signal calibrator, Linux. Uses the quickstart's Python environment
# (sensor_quickstart/.venvSimpleCheck), and sets it up when it is missing or out
# of date: the quickstart's requirements.txt, then the calibrator's own
# (requirements_calibrator.txt: Phidget22, for the load cell of the Force
# profile tab). Only the first run needs the internet.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
QS="$(cd "$HERE/../.." && pwd)"
VENV="$QS/.venvSimpleCheck"
PY="$VENV/bin/python3"

if [ ! -x "$PY" ]; then
    echo "Setting up the Python environment in $VENV ..."
    if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        echo "[ERROR] Python 3.10 or newer was not found. Install it (and python3-venv), then run this again."
        exit 1
    fi
    python3 -m venv "$VENV"
fi

# the quickstart's requirements: the same stamp as its launcher
STAMP="$VENV/requirements.installed"
if ! cmp -s "$QS/requirements.txt" "$STAMP" || ! "$PY" -c "import importlib.util as u, sys; sys.exit(any(u.find_spec(m) is None for m in ('serial', 'websockets', 'pyrobotiqgripper', 'numpy')))" 2>/dev/null; then
    echo "Installing the requirements..."
    "$PY" -m pip install --upgrade pip --quiet
    "$PY" -m pip install -r "$QS/requirements.txt" --quiet
    cp "$QS/requirements.txt" "$STAMP"
fi

# the calibrator's own: not fatal, without Phidget22 only the Force profile tab is unavailable
CSTAMP="$VENV/requirements_calibrator.installed"
if ! cmp -s "$HERE/requirements_calibrator.txt" "$CSTAMP" || ! "$PY" -c "import importlib.util as u, sys; sys.exit(u.find_spec('Phidget22') is None)" 2>/dev/null; then
    echo "Installing the calibrator's requirements (Phidget22)..."
    if "$PY" -m pip install -r "$HERE/requirements_calibrator.txt" --quiet; then
        cp "$HERE/requirements_calibrator.txt" "$CSTAMP"
    else
        echo "[WARNING] Could not install Phidget22: the Force profile tab will not find the load cell."
    fi
fi

exec "$PY" "$HERE/static_signal_calibrator.py" "$@"
