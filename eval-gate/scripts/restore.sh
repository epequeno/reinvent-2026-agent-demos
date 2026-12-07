#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

git checkout -- agent/prompt.py
