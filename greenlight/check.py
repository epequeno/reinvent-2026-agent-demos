#!/usr/bin/env python3
"""Check a Dogwood policy set with AWS Greenlight's CheckAction and AnalyzePolicies.

This calls the same preview service the AWS Greenlight plugin calls:
`greenlight.<region>.api.aws`, signed with the caller's AWS profile. It does not
deploy anything or read live traffic.

    pip install boto3 cbor2
    AWS_PROFILE=personal python check.py
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import boto3
import cbor2
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

ROOT = Path(__file__).parent
SCHEMA = (ROOT / "actions.cedarschema").read_text()
POLICIES = {
    "allow-all": (ROOT / "policies/allow-all.dw").read_text(),
    "refund-limit": (ROOT / "policies/refund-limit.dw").read_text(),
    "refund-limit-redundant": (ROOT / "policies/refund-limit-redundant.dw").read_text(),
}
ACTION = 'Drupe::Action::"refund_order"'
ENVIRONMENT = "AGENT_CORE"


def call(profile: str, region: str, operation: str, body: dict) -> tuple[int, dict, str | None]:
    session = boto3.Session(profile_name=profile, region_name=region)
    creds = session.get_credentials().get_frozen_credentials()
    url = (
        f"https://greenlight.{region}.api.aws"
        f"/service/AWSGreenlight/operation/{operation}"
    )
    payload = cbor2.dumps(body)
    headers = {
        "smithy-protocol": "rpc-v2-cbor",
        "content-type": "application/cbor",
        "user-agent": "greenlight-rule-demo",
    }
    request = AWSRequest(method="POST", url=url, data=payload, headers=headers)
    SigV4Auth(creds, "greenlight", region).add_auth(request)
    prepared = request.prepare()
    req = urllib.request.Request(
        prepared.url,
        data=prepared.body,
        headers=dict(prepared.headers.items()),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=65) as response:
            return (
                response.status,
                cbor2.loads(response.read()),
                response.headers.get("x-amzn-requestid"),
            )
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            detail = cbor2.loads(raw)
        except Exception:
            detail = raw.decode("utf-8", "replace")
        return error.code, detail, error.headers.get("x-amzn-requestid")


def policies(*names: str) -> list[dict]:
    return [{"id": name, "text": POLICIES[name]} for name in names]


def check(profile: str, region: str, names: tuple[str, ...]) -> dict:
    body = {
        "policies": policies(*names),
        "schema": {"actions": SCHEMA},
        "action": ACTION,
        "environment": ENVIRONMENT,
        "claim": "ALWAYS_DENIED",
        "when": "context.input.amount_cents > 50000",
    }
    status, result, request_id = call(profile, region, "CheckAction", body)
    if status != 200:
        raise SystemExit(f"CheckAction failed: HTTP {status}: {result}")
    return {"status": status, "requestId": request_id, "result": result}


def analyze(profile: str, region: str, names: tuple[str, ...]) -> dict:
    body = {
        "policies": policies(*names),
        "schema": {"actions": SCHEMA},
        "environment": ENVIRONMENT,
    }
    status, result, request_id = call(profile, region, "AnalyzePolicies", body)
    if status != 200:
        raise SystemExit(f"AnalyzePolicies failed: HTTP {status}: {result}")
    return {"status": status, "requestId": request_id, "result": result}


def save(name: str, result: dict) -> None:
    (ROOT / "results" / name).write_text(json.dumps(result, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="personal")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    baseline = check(args.profile, args.region, ("allow-all",))
    save("check-baseline.json", baseline)
    print("baseline:", json.dumps(baseline["result"], indent=2))

    corrected = check(args.profile, args.region, ("allow-all", "refund-limit"))
    save("check-corrected.json", corrected)
    print("corrected:", json.dumps(corrected["result"], indent=2))

    analyzed = analyze(
        args.profile,
        args.region,
        ("allow-all", "refund-limit", "refund-limit-redundant"),
    )
    save("analyze-redundant.json", analyzed)
    print("analyze:", json.dumps(analyzed, indent=2))

    if "fails" not in baseline["result"].get("result", {}):
        sys.exit("the baseline should fail the check")
    if "holds" not in corrected["result"].get("result", {}):
        sys.exit("the corrected set should hold the check")
    redundant = analyzed["result"].get("redundancyCheck", {})
    if redundant.get("status") != "VIOLATED":
        sys.exit("the redundant policy should be reported")


if __name__ == "__main__":
    main()
