# The release gate

A support/refund agent, a fixed 20-case dataset, one rule, and two ways to run it:

- **Hosted:** the `experiments` CLI calls the agent, waits for its OpenTelemetry spans in
  `aws/spans`, and scores the traces with AgentCore Evaluations. This is the release gate.
- **Local:** the same dataset and rule run with deterministic code evaluators and no AWS account.
  This is the fast pre-merge reproduction.

## Results

| Run | Path | Cases passed | Exit |
|---|---|---|---|
| Baseline | Hosted | 20/20 | 0 |
| Regressed prompt | Hosted | 15/20, `regressedCases 5` | 1 |
| Restored prompt | Hosted | 20/20 | 0 |
| Baseline | Local | 20/20 | 0 |
| Regressed prompt ×3 | Local | 16/20 each, same 4 cases | 1 |
| Restored prompt | Local | 20/20 | 0 |

Captured under `results/`. The first hosted baseline failed one case on a rubric that demanded an
order lookup for a declined refund; `results/hosted-first-rubric.txt` is that run.

## What the agent does

Three tools:

- `lookup_order` — mock order table.
- `search_policy` — the refund policy corpus.
- `issue_refund` — refuses a refund for an order that was not looked up, and refuses more than
  $500. Escalation is the agent's job, not the tool's.

Provider selection, in order:

| `AGENT_MODEL` | Provider |
|---|---|
| `strands` | Strands Agents + Bedrock, `us.anthropic.claude-haiku-4-5-20251001-v1:0` (hosted path) |
| `bedrock` | Bedrock Converse API, same model |
| `anthropic` | Anthropic API, `claude-haiku-4-5-20251001` |
| `openrouter` (or `OPENROUTER_API_KEY` set) | OpenRouter, `anthropic/claude-haiku-4.5` |
| `scripted` / `scripted-regressed` | Deterministic stand-in for plumbing only |

The scripted stand-in does not read the prompt, so it cannot show a prompt regression. Do not use
its output as evidence.

## Local run

```bash
uv sync
mkdir -p .omni

./scripts/run-gate.sh                      # baseline
./scripts/regress.sh
./scripts/run-gate.sh --rule rules/regression.json --control latest-passed
./scripts/restore.sh
```

Local mode computes the verdict with the SDK's port of the service's rules; output ends in
`(local)`. `scripts/run-gate.sh` clears port 8421, starts the agent, waits for the process it
started, and exits with the verdict.

## Hosted run

Prerequisites, once per account and Region:

1. Transaction Search enabled, so `aws/spans` exists.
2. `aws logs put-resource-policy` allowing `xray.amazonaws.com` to write `aws/spans`, then
   `aws xray update-trace-segment-destination --destination CloudWatchLogs`.
3. An experiments execution role that trusts `cloudwatch.amazonaws.com` (the policy is in the
   CloudWatch Omni Experiments SDK's `docs/permissions.md`).
4. The judge evaluator created from `evals/refund_escalation.md`:

```bash
agentcore eval evaluator llm-as-a-judge create \
  --name RefundEscalation --level SESSION \
  --model us.anthropic.claude-haiku-4-5-20251001-v1:0 \
  --instructions file://evals/refund_escalation.md \
  --rating-scale pass-fail
```

The returned evaluator ID goes in `rules/hosted.json` and `rules/hosted-regression.json`.
The checked-in ID belongs to the account this was built in.

Then:

```bash
export AWS_PROFILE=<profile>
export ROLE_ARN=arn:aws:iam::<account>:role/<experiments-role>
./scripts/run-hosted.sh

./scripts/regress.sh
./scripts/run-hosted.sh --rule rules/hosted-regression.json --control latest-passed
./scripts/restore.sh
```

The script exports the OpenTelemetry settings, tags every span with `session.id`, starts the agent
with `opentelemetry-instrument`, and exits with the service's verdict. A hosted run takes about
five minutes, mostly the service waiting for spans.

## Layout

| Path | What |
|---|---|
| `agent/` | FastAPI agent, tools, prompt, telemetry |
| `cases.jsonl` | 20 cases: happy paths, over-limit refunds, missing orders, PII, multi-turn |
| `evals/` | literal assertions, PII patterns, and the judge rubric |
| `rules/` | `gate.json`, `regression.json` (local); `hosted.json`, `hosted-regression.json` |
| `specs/http-agent.json` | HTTP agent spec: request/response shape and session id |
| `scripts/` | run-gate, run-hosted, regress, restore |
| `results/` | captured runs and the prompt diff |
| `.github/workflows/eval-gate.yml` | the local gate in CI |

## Dataset assertions

The `assertions` field is a list of strings. This project's local evaluator reads three prefixes:

- `must_contain:<text>` — case-insensitive substring.
- `must_not_contain:<text>` — absence.
- `must_contain_any:a|b` — at least one.

A judge-backed evaluator reads the same case text but applies its own rubric.

## Limits

- A judge is a model. The rule can fail on rubric wording, not agent behavior; the first hosted
  baseline did. Version the rubric and spot-check it.
- Local code evaluators see the final text, not the tool calls. The hosted evaluator sees the trace.
- The dataset is 20 cases. It is a release gate, not a benchmark.
