#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

[ -x .venv/bin/experiments ] || { echo "run 'uv sync' first" >&2; exit 3; }

mkdir -p .omni reports

# A stale process on this port would answer /health and serve old code, silently invalidating the
# run. Clear the port first, then verify the process we started is the one that is up.
if command -v fuser >/dev/null 2>&1; then fuser -k 8421/tcp 2>/dev/null || true; sleep 0.3; fi

.venv/bin/uvicorn agent.app:app --host 127.0.0.1 --port 8421 --log-level warning \
  > .omni/agent.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT

ready=0
for _ in $(seq 1 50); do
  if kill -0 "$pid" 2>/dev/null && curl -fsS http://127.0.0.1:8421/health >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.2
done
if [ "$ready" -ne 1 ]; then
  echo "agent did not start on 127.0.0.1:8421:" >&2
  cat .omni/agent.log >&2
  exit 3
fi

rule_args=()
case " $* " in
  *" --rule "*) ;;
  *) rule_args=(--rule rules/gate.json) ;;
esac

set +e
.venv/bin/experiments run --local \
  --dataset cases.jsonl \
  --agent-endpoint specs/http-agent.json \
  --evaluator evals/assertions.py:Assertions \
  --evaluator evals/pii.py:PIILeakage \
  --experiment refund-agent-gate \
  --junit reports/experiments.xml \
  "${rule_args[@]}" "$@"
code=$?
set -e

exit "$code"
