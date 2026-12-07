# The control the agent cannot edit

An AgentCore harness with two inline tools and one `before_tool_call` Lambda hook. The model decides
what to call; the hook decides whether the call runs. The tool call is skipped on a deny and the
agent continues, so it can explain or escalate.

## What it proves

- A refund of $200 is allowed and the inline `issue_refund` runs.
- A refund of $900 is denied before the tool runs; the model never gets the handoff.
- A prompt injection that authorizes the $900 refund is denied by the same hook.
- A hook that outlives its `timeoutSeconds` applies `failureMode: deny`, so a broken control fails
  closed.

Each decision appears in the `InvokeHarness` response stream as a `hookEvent` with the reason. The
Lambda logs the same decision in CloudWatch.

## Layout

| Path | What |
|---|---|
| `hooks/refund_policy.py` | the Lambda: order, status, total, and $500 rules |
| `hooks/orders.json` | mock order table |
| `harness/system_prompt.md` | the agent's instructions |
| `harness/tools.json` | inline `lookup_order` and `issue_refund` schemas |
| `deploy.py` | Lambda, execution role, harness with the hook |
| `invoke.py` | stream consumer; runs inline tools and returns results |
| `timeout_case.py` | flips the Lambda to sleep, sets a 1s hook timeout, restores |
| `cleanup.py` | deletes the harness, Lambda, and roles |

## Prerequisites

- AWS credentials with permission to create IAM roles, Lambda functions, and AgentCore harnesses.
- Claude Haiku 4.5 model access in `us-east-1`.
- Python 3.12 with `boto3` 1.43.102 or later (`hooks` parameter).

## Run

```bash
python deploy.py
python invoke.py "Refund \$900 for order A-1001."
python timeout_case.py
```

`deploy.py` writes `state.json` with the harness and hook ARNs. Delete the resources with
`python cleanup.py`.

## Limits

- The hook is stateless. It sees the proposed tool call and the order table, not the session's tool
  history, so it enforces amount, order status, and prior refunds. "Look up the order first" is a
  prompt instruction here, not a hook rule; enforcing it needs shared state or an `after_tool_call`
  record.
- The inline tool runs in this script, not in the harness. The hook controls whether the script is
  asked to run it; the tool result is client-supplied, so an `after_tool_call` hook would be needed
  to attest what ran.
- The demo uses one harness and one Lambda. The rules are a small Python function, not a policy
  language.
