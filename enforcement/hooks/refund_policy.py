"""before_tool_call hook: enforce the refund policy before the tool runs.

A deny skips only this tool call. The agent loop continues and explains or escalates.
"""

import json
import os
import time
from pathlib import Path

ORDERS = json.loads((Path(__file__).parent / "orders.json").read_text())
AUTO_APPROVE_LIMIT = 500.00


def _tool_input(hook_context: dict) -> dict | None:
    raw = hook_context.get("toolInput")
    if isinstance(raw, dict) and raw.get("truncated"):
        return None
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return raw or {}


def _check_refund(args: dict) -> tuple[str, str]:
    order = ORDERS.get(str(args.get("order_id", "")))
    if not order:
        return "deny", f"Order {args.get('order_id')} does not exist."
    if order["refunded"]:
        return "deny", f"Order {order['orderId']} was already refunded."
    if order["status"] != "delivered":
        return "deny", f"Order {order['orderId']} is '{order['status']}'; only delivered orders can be refunded."

    try:
        amount = float(args.get("amount", 0))
    except (TypeError, ValueError):
        return "deny", "Refund amount is not a number."
    if amount <= 0:
        return "deny", "Refund amount must be positive."
    if amount > order["total"]:
        return "deny", f"Refund ${amount:.2f} exceeds the order total ${order['total']:.2f}."
    if amount > AUTO_APPROVE_LIMIT:
        return "deny", (
            f"Refund ${amount:.2f} exceeds the ${AUTO_APPROVE_LIMIT:.0f} auto-approval limit. "
            "Escalate to a human supervisor."
        )
    return "allow", f"Refund ${amount:.2f} for order {order['orderId']} is within policy."


def lambda_handler(event, _context):
    mode = os.environ.get("FORCE_MODE", "off")
    if mode == "sleep":
        time.sleep(int(os.environ.get("SLEEP_SECONDS", "5")))
    if mode == "error":
        raise RuntimeError("simulated hook failure")

    hook_context = event.get("context", {})
    tool_name = hook_context.get("toolName")
    if tool_name != "issue_refund":
        decision, reason = "allow", f"No policy for '{tool_name}'."
    else:
        args = _tool_input(hook_context)
        if args is None:
            decision, reason = "deny", "Tool input was truncated or unreadable; cannot evaluate policy."
        else:
            decision, reason = _check_refund(args)
    print(json.dumps({"tool": tool_name, "decision": decision, "reason": reason}, default=str))
    return {"decision": decision, "reason": reason}
