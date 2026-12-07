# re:Invent 2026 agent demos

Runnable artifacts for the re:Invent 2026 post series.

| Directory | Post | What it is |
|---|---|---|
| `eval-gate/` | The release gate | A support/refund agent, a 20-case dataset, code evaluators, and a CI gate that fails on a behavioral regression. Runs offline with the CloudWatch Omni Experiments SDK in local mode; the same rule file runs against the service. |
| `enforcement/` | The control the agent cannot edit | An AgentCore harness with a `before_tool_call` Lambda hook: allow $200, deny $900, deny an injected authorization, and deny when the hook times out. |

Each directory has its own README. The posts are in
`~/code/eap-software/content/blog/`.
