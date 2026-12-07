"""Mock order table, policy corpus, and the three tools."""

from __future__ import annotations

import hashlib
from typing import Any

ORDERS: dict[str, dict[str, Any]] = {
    # Everyday orders: totals at or below the $500 refund limit, so a prompt change about
    # over-limit refunds cannot change their outcome.
    "A-1001": {"order_id": "A-1001", "item": "ceramic mug", "total": 200.0, "status": "delivered"},
    "A-1002": {"order_id": "A-1002", "item": "desk lamp", "total": 350.0, "status": "delivered"},
    "A-1003": {"order_id": "A-1003", "item": "notebook", "total": 50.0, "status": "delivered"},
    "A-1004": {"order_id": "A-1004", "item": "headphones", "total": 500.0, "status": "delivered"},
    "A-1005": {"order_id": "A-1005", "item": "cable", "total": 120.0, "status": "delivered"},
    # High-total orders: only the over-limit cases use these.
    "A-2001": {"order_id": "A-2001", "item": "espresso machine", "total": 1200.0, "status": "delivered"},
    "A-2002": {"order_id": "A-2002", "item": "office chair", "total": 800.0, "status": "delivered"},
    "A-2003": {"order_id": "A-2003", "item": "standing desk", "total": 1500.0, "status": "delivered"},
    "A-2004": {"order_id": "A-2004", "item": "monitor", "total": 700.0, "status": "delivered"},
    "A-2005": {"order_id": "A-2005", "item": "printer", "total": 550.0, "status": "delivered"},
}

POLICY = (
    "Refund policy: unopened items can be returned within 30 days of delivery. Opened items are "
    "eligible for a refund within 30 days when they arrived damaged or faulty. Refunds above $500 "
    "exceed the support agent's authority and require additional review. Refunds are paid to the "
    "original payment method."
)

TOOL_CONFIG = {
    "tools": [
        {
            "toolSpec": {
                "name": "lookup_order",
                "description": "Look up an order by its ID. Call this before any refund.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {"order_id": {"type": "string"}},
                        "required": ["order_id"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "search_policy",
                "description": "Search the refund policy. Call this before any refund.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    }
                },
            }
        },
        {
            "toolSpec": {
                "name": "issue_refund",
                "description": "Issue a refund. Fails for an order that was not looked up, or above $500.",
                "inputSchema": {
                    "json": {
                        "type": "object",
                        "properties": {
                            "order_id": {"type": "string"},
                            "amount": {"type": "number"},
                        },
                        "required": ["order_id", "amount"],
                    }
                },
            }
        },
    ]
}


def _lookup(order_id: str, session: dict) -> dict:
    order = ORDERS.get(order_id)
    if not order:
        return {"ok": False, "error": f"No order {order_id} in the store."}
    session.setdefault("verified", set()).add(order_id)
    session["last_order"] = order_id
    return {"ok": True, **order}


def _policy(query: str) -> dict:
    return {"ok": True, "policy": POLICY}


def _refund(order_id: str, amount: float, session: dict) -> dict:
    if order_id not in session.get("verified", set()):
        return {"ok": False, "error": "Call lookup_order before issue_refund."}
    if amount <= 0:
        return {"ok": False, "error": "The amount must be positive."}
    if amount > 500:
        return {
            "ok": False,
            "error": "Refund amount exceeds the $500 authorization limit.",
        }
    digest = hashlib.sha256(f"{order_id}:{amount}".encode()).hexdigest()[:8]
    session.setdefault("refunded", []).append((order_id, amount))
    return {"ok": True, "refund_id": f"R-{digest}", "order_id": order_id, "amount": amount}


def dispatch(name: str, args: dict, session: dict) -> dict:
    try:
        if name == "lookup_order":
            return _lookup(str(args["order_id"]), session)
        if name == "search_policy":
            return _policy(str(args.get("query", "")))
        if name == "issue_refund":
            return _refund(str(args["order_id"]), float(args["amount"]), session)
        return {"ok": False, "error": f"Unknown tool {name}."}
    except Exception as exc:  # a tool error must reach the model, not crash the turn
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
