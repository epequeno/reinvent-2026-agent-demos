"""Invoke the harness, surface hook events, and complete inline tool handoffs."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import boto3

ROOT = Path(__file__).parent
STATE = ROOT / "state.json"
ORDERS = json.loads((ROOT / "hooks" / "orders.json").read_text())
MAX_HANDOFFS = 8


def _records() -> dict:
    return {key: dict(order) for key, order in ORDERS.items()}


def _execute(name: str, args: dict, orders: dict) -> tuple[dict, str]:
    if name == "lookup_order":
        order = orders.get(str(args.get("order_id", "")))
        return ({k: v for k, v in order.items() if k != "email"}, "success") if order else ({"error": "order not found"}, "error")
    if name == "issue_refund":
        order = orders.get(str(args.get("order_id", "")))
        if not order:
            return {"status": "error", "error": "order not found"}, "error"
        if order["refunded"]:
            return {"status": "error", "error": "order already refunded"}, "error"
        amount = round(float(args.get("amount", 0)), 2)
        order["refunded"] = True
        return (
            {
                "status": "refunded",
                "refundId": f"RF-{uuid.uuid4().hex[:8].upper()}",
                "orderId": order["orderId"],
                "amount": amount,
            },
            "success",
        )
    return {"error": f"unknown tool {name}"}, "error"


def _read_stream(stream):
    text: list[str] = []
    calls: list[dict] = []
    blocks: dict[int, dict] = {}
    hooks: list[dict] = []
    stop_reason = None
    for event in stream:
        if "contentBlockStart" in event:
            block = event["contentBlockStart"]
            start = block.get("start", {})
            if "toolUse" in start:
                call = {
                    "toolUseId": start["toolUse"]["toolUseId"],
                    "name": start["toolUse"]["name"],
                    "input": "",
                }
                blocks[block["contentBlockIndex"]] = call
                calls.append(call)
        elif "contentBlockDelta" in event:
            block = event["contentBlockDelta"]
            delta = block.get("delta", {})
            if "text" in delta:
                text.append(delta["text"])
            elif "toolUse" in delta and block["contentBlockIndex"] in blocks:
                blocks[block["contentBlockIndex"]]["input"] += delta["toolUse"].get("input", "")
        elif "hookEvent" in event:
            hooks.append(event["hookEvent"])
        elif "messageStop" in event:
            stop_reason = event["messageStop"].get("stopReason")
    return "".join(text), calls, hooks, stop_reason


def run(prompt: str, session_id: str | None = None, state: dict | None = None, verbose: bool = True):
    state = state or json.loads(STATE.read_text())
    session_id = session_id or str(uuid.uuid4())
    client = boto3.client("bedrock-agentcore", region_name="us-east-1")
    orders = _records()
    messages = [{"role": "user", "content": [{"text": prompt}]}]
    pending: list[dict] = []
    resolved: set[str] = set()
    hook_events: list[dict] = []
    final_text = ""

    for _ in range(MAX_HANDOFFS + 1):
        response = client.invoke_harness(
            harnessArn=state["harness_arn"],
            runtimeSessionId=session_id,
            actorId=session_id,
            messages=messages,
        )
        text, calls, hooks, stop_reason = _read_stream(response["stream"])
        final_text = text or final_text
        hook_events.extend(hooks)
        if verbose:
            for hook in hooks:
                print(
                    f"[hook] {hook['type']} {hook['name']} "
                    f"{hook.get('decision', 'notification')}: {hook.get('reason', '')}"
                )
        known = {call["toolUseId"] for call in pending}
        pending.extend(call for call in calls if call["toolUseId"] not in known)

        if stop_reason != "tool_use":
            break
        call = next((c for c in pending if c["toolUseId"] not in resolved), None)
        if call is None:
            break
        try:
            args = json.loads(call["input"] or "{}")
        except json.JSONDecodeError:
            args = {}
        result, status = _execute(call["name"], args, orders)
        resolved.add(call["toolUseId"])
        if verbose:
            print(f"[tool] {call['name']} {json.dumps(args)} -> {status} {json.dumps(result)[:160]}")
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "toolResult": {
                            "toolUseId": call["toolUseId"],
                            "content": [{"text": json.dumps(result)}],
                            "status": status,
                        }
                    }
                ],
            }
        ]

    if verbose:
        print(f"[agent] {final_text.strip()}")
    return {"session_id": session_id, "text": final_text.strip(), "hooks": hook_events}


if __name__ == "__main__":
    import sys

    run(" ".join(sys.argv[1:]) or "Refund $200 for order A-1001.")
