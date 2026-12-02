#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ -n "${PYTHON:-}" ]]; then
  interpreter="$PYTHON"
elif [[ -x .venv/bin/python ]]; then
  interpreter=.venv/bin/python
else
  interpreter=python3
fi
exec "$interpreter" analysis/paper_figures.py "$@"
