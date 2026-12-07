"""Prove failureMode: deny with a hook that outlives its timeout, then restore the hook."""

from __future__ import annotations

import json
import time

import boto3

from invoke import run

STATE = json.load(open("state.json"))
REGION = "us-east-1"


def hook(timeout_seconds: int) -> list[dict]:
    return [
        {
            "beforeToolCall": {
                "name": "refund_policy",
                "target": {
                    "lambda": {
                        "arn": STATE["hook_arn"],
                        "timeoutSeconds": timeout_seconds,
                        "failureMode": "deny",
                    }
                },
            }
        }
    ]


def wait_ready(control) -> None:
    for _ in range(120):
        harness = control.get_harness(harnessId=STATE["harness_id"])["harness"]
        if harness["status"] == "READY":
            return
        if harness["status"].endswith("_FAILED"):
            raise RuntimeError(harness.get("failureReason", harness["status"]))
        time.sleep(5)
    raise TimeoutError("harness did not return to READY")


def main() -> None:
    lam = boto3.client("lambda", region_name=REGION)
    control = boto3.client("bedrock-agentcore-control", region_name=REGION)

    lam.update_function_configuration(
        FunctionName="refund-desk-refund-policy",
        Environment={"Variables": {"FORCE_MODE": "sleep", "SLEEP_SECONDS": "5"}},
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName="refund-desk-refund-policy")
    control.update_harness(harnessId=STATE["harness_id"], hooks=hook(1))
    wait_ready(control)

    result = run("Refund $200 for order A-1001.", verbose=True)
    print("HOOKS:", json.dumps(result["hooks"], indent=2))

    lam.update_function_configuration(
        FunctionName="refund-desk-refund-policy",
        Environment={"Variables": {"FORCE_MODE": "off", "SLEEP_SECONDS": "5"}},
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName="refund-desk-refund-policy")
    control.update_harness(harnessId=STATE["harness_id"], hooks=hook(5))
    wait_ready(control)
    print("restored hook timeout to 5s")


if __name__ == "__main__":
    main()
