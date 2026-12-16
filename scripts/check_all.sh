#!/usr/bin/env bash
# Runs everything: unit tests (no key, no network), the offline demo, the secret scan.
# Uses .venv/bin/python when it exists so the xai-sdk request checks run too; otherwise they are skipped.
set -euo pipefail
cd "$(dirname "$0")/.."
unset XAI_API_KEY
PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python
"$PY" -m unittest discover -s tests -t . -v
rm -rf demo-out
"$PY" -m cringe_index run --offline samples/feeds --feeds samples/feeds.json --mock samples/mock_reply.json --exclude-links samples/exclude-links.txt --now 2026-12-15T09:00:00Z --out demo-out
"$PY" scripts/secret_scan.py .
"$PY" scripts/make_state.py --check
