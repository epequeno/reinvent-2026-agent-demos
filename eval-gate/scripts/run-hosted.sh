#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

[ -x .venv/bin/experiments ] || { echo "run 'uv sync' first" >&2; exit 3; }
export AWS_PROFILE="${AWS_PROFILE:-personal}"
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
export AGENT_MODEL="${AGENT_MODEL:-strands}"
export INSTRUMENT_OPENAI=0

export AGENT_OBSERVABILITY_ENABLED=true
export AWS_GENAI_CONTENT_EXTRACTION_OPT_OUT=true
export OTEL_PYTHON_DISTRO=aws_distro
export OTEL_PYTHON_CONFIGURATOR=aws_configurator
export OTEL_RESOURCE_ATTRIBUTES="service.name=refund-agent,deployment.environment.name=demo"
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT="https://xray.${AWS_DEFAULT_REGION}.amazonaws.com/v1/traces"
export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
export OTEL_TRACES_EXPORTER=otlp
export OTEL_LOGS_EXPORTER=none
export OTEL_METRICS_EXPORTER=none

ROLE_ARN="${ROLE_ARN:?set ROLE_ARN to the experiments execution role}"

mkdir -p .omni reports
if command -v fuser >/dev/null 2>&1; then fuser -k 8421/tcp 2>/dev/null || true; sleep 0.3; fi

.venv/bin/opentelemetry-instrument .venv/bin/uvicorn agent.app:app \
  --host 127.0.0.1 --port 8421 --log-level warning > .omni/agent-otel.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT

ready=0
for _ in $(seq 1 60); do
  if kill -0 "$pid" 2>/dev/null && curl -fsS http://127.0.0.1:8421/health >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.3
done
if [ "$ready" -ne 1 ]; then
  echo "instrumented agent did not start:" >&2
  cat .omni/agent-otel.log >&2
  exit 3
fi

rule_args=()
case " $* " in
  *" --rule "*) ;;
  *) rule_args=(--rule rules/hosted.json) ;;
esac

set +e
.venv/bin/experiments run \
  --experiment refund-agent-hosted \
  --dataset cases.jsonl \
  --agent-endpoint specs/http-agent.json \
  --service-name refund-agent \
  --environment demo \
  --evaluators ThirdParty.DeepEval.PIILeakage \
  --execution-role-arn "$ROLE_ARN" \
  --agentcore-region us-east-1 \
  --region us-east-1 \
  "${rule_args[@]}" "$@"
code=$?
set -e

exit "$code"
