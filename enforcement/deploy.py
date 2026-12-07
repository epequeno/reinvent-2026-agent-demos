"""Provision the hook Lambda, the harness execution role, and the harness with its hook."""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).parent
STATE = ROOT / "state.json"
REGION = "us-east-1"
MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
HOOK_FUNCTION = "refund-desk-refund-policy"
LAMBDA_ROLE = "refund-desk-hook-lambda"
HARNESS_ROLE = "refund-desk-harness"
HARNESS_NAME = "RefundDeskHooks"


def clients():
    return {
        "iam": boto3.client("iam"),
        "lambda": boto3.client("lambda", region_name=REGION),
        "control": boto3.client("bedrock-agentcore-control", region_name=REGION),
        "sts": boto3.client("sts"),
    }


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, indent=2))


def role(cli, name: str, trust: dict) -> dict:
    try:
        return cli["iam"].create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps(trust))["Role"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "EntityAlreadyExists":
            raise
        return cli["iam"].get_role(RoleName=name)["Role"]


def wait_harness(cli, harness_id: str, timeout: int = 600) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        harness = cli["control"].get_harness(harnessId=harness_id)["harness"]
        if harness["status"] == "READY":
            return harness
        if harness["status"].endswith("_FAILED"):
            raise RuntimeError(f"harness {harness['status']}: {harness.get('failureReason', '')}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"harness not READY after {timeout}s: {harness['status']}")
        time.sleep(5)


def lambda_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / "hooks" / "refund_policy.py", "refund_policy.py")
        archive.write(ROOT / "hooks" / "orders.json", "orders.json")
    return buffer.getvalue()


def ensure_lambda(cli, role_arn: str) -> str:
    env = {"Variables": {"FORCE_MODE": "off", "SLEEP_SECONDS": "5"}}
    fn = None
    for attempt in range(12):
        try:
            fn = cli["lambda"].create_function(
                FunctionName=HOOK_FUNCTION,
                Runtime="python3.12",
                Role=role_arn,
                Handler="refund_policy.lambda_handler",
                Code={"ZipFile": lambda_zip()},
                Timeout=15,
                MemorySize=256,
                Environment=env,
                Description="AgentCore harness before_tool_call refund policy hook",
            )
            break
        except ClientError as exc:
            code = exc.response["Error"]["Code"]
            if code == "ResourceConflictException":
                for _ in range(60):
                    current = cli["lambda"].get_function_configuration(FunctionName=HOOK_FUNCTION)
                    if current.get("State") == "Active" and current.get("LastUpdateStatus") in (
                        None,
                        "Successful",
                    ):
                        break
                    time.sleep(2)
                cli["lambda"].update_function_code(FunctionName=HOOK_FUNCTION, ZipFile=lambda_zip())
                cli["lambda"].get_waiter("function_updated_v2").wait(FunctionName=HOOK_FUNCTION)
                cli["lambda"].update_function_configuration(FunctionName=HOOK_FUNCTION, Environment=env)
                cli["lambda"].get_waiter("function_updated_v2").wait(FunctionName=HOOK_FUNCTION)
                fn = cli["lambda"].get_function(FunctionName=HOOK_FUNCTION)
                break
            if code in ("InvalidParameterValueException", "AccessDeniedException") and attempt < 11:
                print(f"waiting for the Lambda role to propagate ({code})")
                time.sleep(5)
                continue
            raise
    if fn is None:
        raise RuntimeError("could not create the hook Lambda")
    cli["lambda"].get_waiter("function_active_v2").wait(FunctionName=HOOK_FUNCTION)
    return fn.get("FunctionArn") or cli["lambda"].get_function(FunctionName=HOOK_FUNCTION)["Configuration"]["FunctionArn"]


def harness_policy(account_id: str, hook_arn: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "BedrockInvokeModel",
                "Effect": "Allow",
                "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                "Resource": [
                    "arn:aws:bedrock:*::foundation-model/*",
                    "arn:aws:bedrock:*:*:inference-profile/*",
                ],
            },
            {
                "Sid": "Observability",
                "Effect": "Allow",
                "Action": ["xray:PutTraceSegments", "xray:PutTelemetryRecords"],
                "Resource": "*",
            },
            {
                "Sid": "HarnessLogs",
                "Effect": "Allow",
                "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": [
                    "arn:aws:logs:*:*:log-group:/aws/bedrock-agentcore/runtimes/*",
                    "arn:aws:logs:*:*:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*",
                ],
            },
            {
                "Sid": "HarnessMemory",
                "Effect": "Allow",
                "Action": [
                    "bedrock-agentcore:CreateEvent",
                    "bedrock-agentcore:ListEvents",
                    "bedrock-agentcore:GetEvent",
                    "bedrock-agentcore:RetrieveMemoryRecords",
                ],
                "Resource": f"arn:aws:bedrock-agentcore:*:{account_id}:memory/*",
            },
            {
                "Sid": "InvokeHookLambda",
                "Effect": "Allow",
                "Action": "lambda:InvokeFunction",
                "Resource": hook_arn,
            },
        ],
    }


def create_harness(cli, role_arn: str, hook_arn: str) -> dict:
    tools = json.loads((ROOT / "harness" / "tools.json").read_text())
    prompt = (ROOT / "harness" / "system_prompt.md").read_text()
    hooks = [
        {
            "beforeToolCall": {
                "name": "refund_policy",
                "target": {
                    "lambda": {
                        "arn": hook_arn,
                        "timeoutSeconds": 5,
                        "failureMode": "deny",
                    }
                },
            }
        }
    ]
    kwargs = dict(
        harnessName=HARNESS_NAME,
        executionRoleArn=role_arn,
        model={"bedrockModelConfig": {"modelId": MODEL_ID}},
        systemPrompt=[{"text": prompt}],
        tools=tools,
        hooks=hooks,
        maxIterations=12,
    )
    try:
        return cli["control"].create_harness(allowedTools=["@lookup_order", "@issue_refund"], **kwargs)["harness"]
    except Exception as exc:  # allowedTools is not in every API model version
        print(f"allowedTools rejected ({exc}); retrying without it")
        return cli["control"].create_harness(**kwargs)["harness"]


def main() -> None:
    cli = clients()
    account_id = cli["sts"].get_caller_identity()["Account"]
    state = load_state()

    lambda_role = role(
        cli,
        LAMBDA_ROLE,
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "lambda.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        },
    )
    cli["iam"].attach_role_policy(
        RoleName=LAMBDA_ROLE,
        PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
    )
    hook_arn = ensure_lambda(cli, lambda_role["Arn"])
    print(f"hook lambda: {hook_arn}")

    harness_role = role(
        cli,
        HARNESS_ROLE,
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "bedrock-agentcore.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                    "Condition": {"StringEquals": {"aws:SourceAccount": account_id}},
                }
            ],
        },
    )
    cli["iam"].put_role_policy(
        RoleName=HARNESS_ROLE,
        PolicyName="RefundDeskHarnessPolicy",
        PolicyDocument=json.dumps(harness_policy(account_id, hook_arn)),
    )
    time.sleep(10)

    harness = create_harness(cli, harness_role["Arn"], hook_arn)
    harness_id = harness["harnessId"]
    wait_harness(cli, harness_id)
    state.update(
        account_id=account_id,
        lambda_role_arn=lambda_role["Arn"],
        harness_role_arn=harness_role["Arn"],
        hook_arn=hook_arn,
        harness_id=harness_id,
        harness_arn=harness["arn"],
    )
    save_state(state)
    print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
