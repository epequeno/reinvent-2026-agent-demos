"""Delete the harness, hook Lambda, and roles created by deploy.py."""

from __future__ import annotations

import json
from pathlib import Path

import boto3

ROOT = Path(__file__).parent
STATE = ROOT / "state.json"
REGION = "us-east-1"


def attempt(label: str, fn) -> None:
    try:
        fn()
        print(f"deleted {label}")
    except Exception as exc:
        print(f"skip {label}: {exc}")


def main() -> None:
    if not STATE.exists():
        print("no state.json")
        return
    state = json.loads(STATE.read_text())
    control = boto3.client("bedrock-agentcore-control", region_name=REGION)
    lam = boto3.client("lambda", region_name=REGION)
    iam = boto3.client("iam")

    attempt("harness", lambda: control.delete_harness(harnessId=state["harness_id"]))
    attempt("lambda", lambda: lam.delete_function(FunctionName="refund-desk-refund-policy"))
    attempt(
        "harness policy",
        lambda: iam.delete_role_policy(RoleName="refund-desk-harness", PolicyName="RefundDeskHarnessPolicy"),
    )
    attempt("harness role", lambda: iam.delete_role(RoleName="refund-desk-harness"))
    attempt(
        "lambda managed policy",
        lambda: iam.detach_role_policy(
            RoleName="refund-desk-hook-lambda",
            PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
        ),
    )
    attempt("lambda role", lambda: iam.delete_role(RoleName="refund-desk-hook-lambda"))
    STATE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
