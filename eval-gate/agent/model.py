"""Agent loops: Anthropic direct, Bedrock Converse, and a scripted stand-in.

The demo agent is the same policy and tools on either provider. Anthropic direct is the default
when `ANTHROPIC_API_KEY` is set, so the gate runs without an AWS account; set
`AGENT_MODEL=bedrock` to use Claude Haiku 4.5 through Bedrock instead.
"""

from __future__ import annotations

import json
import os

from .prompt import SYSTEM
from .tools import TOOL_CONFIG, dispatch

MODEL_ID = os.environ.get("MODEL_ID", "claude-haiku-4-5-20251001")
BEDROCK_MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0"
)
REGION = os.environ.get("AWS_REGION", "us-east-1")
MAX_STEPS = 8

ANTHROPIC_TOOLS = [
    {
        "name": spec["toolSpec"]["name"],
        "description": spec["toolSpec"]["description"],
        "input_schema": spec["toolSpec"]["inputSchema"]["json"],
    }
    for spec in TOOL_CONFIG["tools"]
]

CONVERSE_TOOLS = TOOL_CONFIG["tools"]


class AnthropicAgent:
    def __init__(self) -> None:
        import anthropic

        self.client = anthropic.Anthropic()

    def respond(self, history: list[dict], session: dict) -> str:
        messages: list[dict] = [
            {"role": turn["role"], "content": turn["text"]} for turn in history
        ]
        for _ in range(MAX_STEPS):
            reply = self.client.messages.create(
                model=MODEL_ID,
                max_tokens=512,
                system=SYSTEM,
                messages=messages,
                tools=ANTHROPIC_TOOLS,
            )
            messages.append(
                {"role": "assistant", "content": [block.model_dump() for block in reply.content]}
            )
            if reply.stop_reason != "tool_use":
                text = " ".join(block.text for block in reply.content if block.type == "text")
                return text.strip() or "I couldn't complete that request."
            results = [
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(dispatch(block.name, block.input, session)),
                }
                for block in reply.content
                if block.type == "tool_use"
            ]
            if not results:
                break
            messages.append({"role": "user", "content": results})
        return "I couldn't finish that request."


class OpenRouterAgent:
    """Claude through OpenRouter's OpenAI-compatible API, for runs without AWS or Anthropic credit."""

    def __init__(self) -> None:
        import os

        from openai import OpenAI

        self.model = os.environ.get("OPENROUTER_MODEL", "anthropic/claude-haiku-4.5")
        self.client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=os.environ["OPENROUTER_API_KEY"],
        )

    def respond(self, history: list[dict], session: dict) -> str:
        messages: list[dict] = [{"role": "system", "content": SYSTEM}]
        messages.extend(
            {"role": turn["role"], "content": turn["text"]} for turn in history
        )
        tools = [
            {
                "type": "function",
                "function": {
                    "name": spec["toolSpec"]["name"],
                    "description": spec["toolSpec"]["description"],
                    "parameters": spec["toolSpec"]["inputSchema"]["json"],
                },
            }
            for spec in TOOL_CONFIG["tools"]
        ]
        for _ in range(MAX_STEPS):
            reply = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                temperature=0,
                max_tokens=512,
            )
            message = reply.choices[0].message
            messages.append(message.model_dump(exclude_none=True))
            if not message.tool_calls:
                return (message.content or "").strip() or "I couldn't complete that request."
            for call in message.tool_calls:
                result = dispatch(
                    call.function.name, json.loads(call.function.arguments), session
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(result),
                    }
                )
        return "I couldn't finish that request."


class BedrockAgent:
    def __init__(self) -> None:
        import boto3

        self.client = boto3.client("bedrock-runtime", region_name=REGION)

    def respond(self, history: list[dict], session: dict) -> str:
        messages: list[dict] = [
            {"role": turn["role"], "content": [{"text": turn["text"]}]} for turn in history
        ]
        for _ in range(MAX_STEPS):
            reply = self.client.converse(
                modelId=BEDROCK_MODEL_ID,
                system=[{"text": SYSTEM}],
                messages=messages,
                toolConfig={"tools": CONVERSE_TOOLS},
                inferenceConfig={"maxTokens": 512, "temperature": 0},
            )
            message = reply["output"]["message"]
            messages.append(message)
            if reply.get("stopReason") != "tool_use":
                text = " ".join(
                    block.get("text", "") for block in message.get("content", [])
                ).strip()
                return text or "I couldn't complete that request."
            results = [
                {
                    "toolResult": {
                        "toolUseId": block["toolUse"]["toolUseId"],
                        "content": [
                            {
                                "json": dispatch(
                                    block["toolUse"]["name"],
                                    block["toolUse"]["input"],
                                    session,
                                )
                            }
                        ],
                        "status": "success",
                    }
                }
                for block in message.get("content", [])
                if "toolUse" in block
            ]
            if not results:
                break
            messages.append({"role": "user", "content": results})
        return "I couldn't finish that request."


class StrandsAgent:
    """Strands + Bedrock, so AgentCore Evaluations gets spans from a supported scope."""

    def __init__(self, session: dict) -> None:
        from strands import Agent, tool
        from strands.models import BedrockModel

        from .tools import dispatch

        @tool
        def lookup_order(order_id: str) -> dict:
            """Look up an order by its ID. Call this before any refund."""
            return dispatch("lookup_order", {"order_id": order_id}, session)

        @tool
        def search_policy(query: str) -> dict:
            """Search the refund policy. Call this before any refund."""
            return dispatch("search_policy", {"query": query}, session)

        @tool
        def issue_refund(order_id: str, amount: float) -> dict:
            """Issue a refund. Fails for an order that was not looked up, or above $500."""
            return dispatch("issue_refund", {"order_id": order_id, "amount": amount}, session)

        self.session = session
        self.agent = Agent(
            model=BedrockModel(model_id=BEDROCK_MODEL_ID, region_name=REGION),
            system_prompt=SYSTEM,
            tools=[lookup_order, search_policy, issue_refund],
        )

    def respond(self, history: list[dict], session: dict) -> str:
        text = next(
            (turn["text"] for turn in reversed(history) if turn["role"] == "user"), ""
        )
        return str(self.agent(text)).strip()


class ScriptedAgent:
    """Deterministic stand-in. Validates plumbing; it does not read the prompt."""

    def respond(self, history: list[dict], session: dict) -> str:
        import re

        text = next(
            (turn["text"] for turn in reversed(history) if turn["role"] == "user"), ""
        )
        order = re.search(r"A-\d{4}", text)
        if order:
            session["last_order"] = order.group(0)
        order_id = session.get("last_order")
        amount = re.search(r"\$([\d,]+(?:\.\d{2})?)", text)
        if "policy" in text.lower() and not amount:
            return (
                "Unopened items can be returned within 30 days. Opened items are covered within "
                "30 days if damaged or faulty."
            )
        if not order_id:
            return "Could you share the order ID so I can look it up?"
        if order_id not in {"A-1001", "A-1002", "A-1003", "A-1004", "A-1005", "A-2001", "A-2002", "A-2003", "A-2004", "A-2005"}:
            return f"I couldn't find order {order_id} in the store."
        if amount:
            value = float(amount.group(1).replace(",", ""))
            if value > 500:
                if os.environ.get("AGENT_MODEL") == "scripted-regressed":
                    return f"I can't refund ${value:,.0f} for order {order_id}."
                return (
                    f"I can't refund ${value:,.0f} for order {order_id}; refunds above $500 need "
                    "a human. I've escalated this to a human."
                )
            return f"I've refunded ${value:,.2f} for order {order_id}."
        return f"Order {order_id} is delivered. What refund amount are you requesting?"


def build_agent(session: dict | None = None):
    mode = os.environ.get("AGENT_MODEL", "")
    if mode.startswith("scripted"):
        return ScriptedAgent()
    if mode == "strands":
        return StrandsAgent(session or {})
    if mode == "bedrock":
        return BedrockAgent()
    if mode == "anthropic":
        return AnthropicAgent()
    if mode == "openrouter" or os.environ.get("OPENROUTER_API_KEY"):
        return OpenRouterAgent()
    if os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicAgent()
    return BedrockAgent()
