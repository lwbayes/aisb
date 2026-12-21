#!/usr/bin/env bash
# Build reader/*.html, the browser copy of the labs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ -d .venv ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

python aisb_utils/build_reader.py
