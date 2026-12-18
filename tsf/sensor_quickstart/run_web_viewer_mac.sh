#!/usr/bin/env bash
# Through bash, so it runs even where the executable bit was lost (a ZIP download).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$SCRIPT_DIR/run_quick_connect_mac.sh" --web "$@"
