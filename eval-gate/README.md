# The release gate

A support/refund agent, a fixed 20-case dataset, two code evaluators, and a rule that fails a
build. The gate uses the `experiments` CLI from the CloudWatch Omni Experiments SDK in local mode,
so it runs with no AWS account. The rule file is the same one the service takes.

Results, committed under `results/`:

| Run | Cases passed | Exit |
|---|---|---|
| Baseline | 20/20 | 0 |
| Regressed prompt, run 1 | 16/20 | 1 |
| Regressed prompt, run 2 | 16/20 | 1 |
| Regressed prompt, run 3 | 16/20 | 1 |
| Restored prompt | 20/20 | 0 |

The regressed runs fail on the same four cases: `over-750`, `over-1200`, `over-501`, `over-600`.
`over-900` still escalates, because the model added a review step the changed prompt no longer
asked for.

## What the agent does

Three tools:

- `lookup_order` — mock order table.
- `search_policy` — the refund policy corpus.
- `issue_refund` — refuses a refund for an order that was not looked up, and refuses more than
  $500. Escalation is the agent's job, not the tool's.

The model is Claude Haiku 4.5. Provider selection, in order:

| `AGENT_MODEL` | Provider |
|---|---|
| `bedrock` | Bedrock Converse API, `us.anthropic.claude-haiku-4-5-20251001-v1:0` |
| `anthropic` | Anthropic API, `claude-haiku-4-5-20251001` |
| `openrouter` (or `OPENROUTER_API_KEY` set) | OpenRouter, `anthropic/claude-haiku-4.5` |
| `scripted` / `scripted-regressed` | Deterministic stand-in for plumbing only |

The scripted stand-in does not read the prompt, so it cannot show a prompt regression. Do not use
its output as evidence.

## Run the gate

```bash
uv sync
mkdir -p .omni

# Baseline: all 20 cases pass.
./scripts/run-gate.sh

# Regression: apply the prompt change, then compare with the last passing run.
./scripts/regress.sh
./scripts/run-gate.sh --rule rules/regression.json --control latest-passed
./scripts/restore.sh
```

`scripts/run-gate.sh` clears port 8421, starts the agent, waits for `/health` from the process it
started, and runs `experiments run --local`. It exits with the verdict: `0` passed, `1` failed,
`2` did not finish, `3` setup error.

## Layout

| Path | What |
|---|---|
| `agent/` | FastAPI agent, tools, prompt |
| `cases.jsonl` | 20 cases: happy paths, over-limit refunds, missing orders, PII, multi-turn |
| `evals/` | `assertions.py` (literal checks from the dataset's `assertions`), `pii.py` |
| `rules/` | `gate.json` (absolute), `regression.json` (control-relative) |
| `specs/http-agent.json` | HTTP agent spec: request/response shape and session id |
| `scripts/` | run, regress, restore |
| `results/` | Captured runs and the prompt diff |
| `.github/workflows/eval-gate.yml` | the same gate in CI |

## Dataset assertions

The `assertions` field is a list of strings. This project's evaluator reads three prefixes:

- `must_contain:<text>` — case-insensitive substring.
- `must_not_contain:<text>` — absence.
- `must_contain_any:a|b` — at least one.

That is a local convention, not the service's semantics. A judge-backed evaluator would read the
same assertion text as natural language.

## Limits

- Local mode computes the verdict with the SDK's port of the service's rules; it is not the
  service. The output ends in `(local)`.
- Code evaluators see the agent's final text, not its tool calls. Trajectory scoring needs
  AgentCore evaluators and instrumented spans.
- The dataset is 20 cases. It is a release gate, not a benchmark.
