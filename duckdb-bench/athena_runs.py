#!/usr/bin/env python3
"""Run the two queries five times on Athena engine v3 and Athena powered by DuckDB.

Requires BENCH_BUCKET in the environment and AWS credentials for the profile.
Writes results/athena-runs.json and prints medians.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)
DB = "eap_duckdb_bench"
BUCKET = os.environ.get("BENCH_BUCKET")
PROFILE = os.environ.get("BENCH_PROFILE", "personal")
REGION = os.environ.get("BENCH_REGION", "us-east-1")
V3 = os.environ.get("BENCH_WORKGROUP_V3", "primary")
DUCK = os.environ.get("BENCH_WORKGROUP_DUCKDB", "eap-duckdb-bench")
RUNS = 5
if not BUCKET:
    sys.exit("set BENCH_BUCKET")

QUERIES = {
    "q6": (ROOT / "queries/q6.sql").read_text(),
    "q17": (ROOT / "queries/q17.sql").read_text(),
}


def client():
    return boto3.Session(profile_name=PROFILE, region_name=REGION).client("athena")


def one(engine: str, workgroup: str, sql: str) -> dict:
    athena = client()
    kwargs = {"QueryString": sql, "WorkGroup": workgroup}
    if engine == "v3":
        kwargs["ResultConfiguration"] = {
            "OutputLocation": f"s3://{BUCKET}/athena-results/"
        }
    started = time.perf_counter()
    qid = athena.start_query_execution(**kwargs)["QueryExecutionId"]
    while True:
        execution = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = execution["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.5)
    wall_ms = round((time.perf_counter() - started) * 1000, 1)
    if state != "SUCCEEDED":
        return {
            "engine": engine,
            "queryId": qid,
            "state": state,
            "reason": execution["Status"].get("StateChangeReason"),
        }
    rows = athena.get_query_results(QueryExecutionId=qid)["ResultSet"]["Rows"]
    value = rows[1]["Data"][0].get("VarCharValue") if len(rows) > 1 else None
    return {
        "engine": engine,
        "workgroup": workgroup,
        "queryId": qid,
        "state": state,
        "wallMs": wall_ms,
        "statistics": execution["Statistics"],
        "value": value,
    }


def main() -> None:
    runs = []
    for engine, workgroup in (("v3", V3), ("duckdb", DUCK)):
        for name, sql in QUERIES.items():
            for attempt in range(RUNS):
                result = one(engine, workgroup, sql)
                result.update({"query": name, "attempt": attempt})
                runs.append(result)
                print(
                    engine,
                    name,
                    attempt,
                    result.get("wallMs"),
                    result.get("statistics", {}).get("EngineExecutionTimeInMillis"),
                    result.get("statistics", {}).get("DataScannedInBytes"),
                    result.get("state"),
                )
                time.sleep(1)

    (RESULTS / "athena-runs.json").write_text(json.dumps(runs, indent=2) + "\n")

    print("\nmedians")
    for engine in ("v3", "duckdb"):
        for name in QUERIES:
            ok = [
                r
                for r in runs
                if r["engine"] == engine and r["query"] == name and r["state"] == "SUCCEEDED"
            ]
            if not ok:
                print(engine, name, "no successful runs")
                continue
            engine_ms = statistics.median(
                r["statistics"]["EngineExecutionTimeInMillis"] for r in ok
            )
            wall_ms = statistics.median(r["wallMs"] for r in ok)
            scanned = statistics.median(
                r["statistics"]["DataScannedInBytes"] for r in ok
            )
            print(
                f"{engine} {name}: engine {engine_ms} ms, wall {wall_ms} ms, "
                f"scanned {scanned} bytes, cost ${scanned / 1e12 * 5:.8f}"
            )


if __name__ == "__main__":
    main()
