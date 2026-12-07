#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

cp agent/prompt_regressed.py agent/prompt.py
git --no-pager diff -- agent/prompt.py || true
