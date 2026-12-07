#!/usr/bin/env python3
"""Summarize the local and Athena runs into results/summary.json."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
PRICE_PER_TB = 5.0

athena = json.loads((RESULTS / "athena-runs.json").read_text())
local = json.loads((RESULTS / "local-runs.json").read_text())


def median(values):
    return statistics.median(values)


summary = {
    "dataset": {
        "name": "TPC-H SF1",
        "files": {
            "lineitem.parquet": (ROOT / "data/lineitem.parquet").stat().st_size,
            "part.parquet": (ROOT / "data/part.parquet").stat().st_size,
        },
    },
    "localEnvironment": local["environment"],
    "pricePerTB": PRICE_PER_TB,
    "athena": {},
    "local": {},
}


for engine in ("v3", "duckdb"):
    for name in ("q6", "q17"):
        ok = [
            r
            for r in athena
            if r["engine"] == engine
            and r["query"] == name
            and r["state"] == "SUCCEEDED"
        ]
        scanned = median(r["statistics"]["DataScannedInBytes"] for r in ok)
        summary["athena"][f"{engine}:{name}"] = {
            "runs": len(ok),
            "engineMs": median(r["statistics"]["EngineExecutionTimeInMillis"] for r in ok),
            "wallMs": median(r["wallMs"] for r in ok),
            "dataScannedBytes": scanned,
            "costUsd": scanned / 1e12 * PRICE_PER_TB,
            "value": ok[0]["value"],
        }

for name in ("q6", "q17"):
    ok = [r for r in local["runs"] if r["query"] == name]
    summary["local"][name] = {
        "runs": len(ok),
        "wallMs": median(r["wallMs"] for r in ok),
        "value": ok[0]["value"],
    }

(RESULTS / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

print("query  local_ms  v3_engine  v3_wall  duck_engine  duck_wall  v3_MB  duck_MB")
for name in ("q6", "q17"):
    a3 = summary["athena"][f"v3:{name}"]
    ad = summary["athena"][f"duckdb:{name}"]
    print(
        f"{name:5} {summary['local'][name]['wallMs']:9.1f} "
        f"{a3['engineMs']:9.0f} {a3['wallMs']:8.0f} "
        f"{ad['engineMs']:11.0f} {ad['wallMs']:9.0f} "
        f"{a3['dataScannedBytes']/1e6:6.1f} {ad['dataScannedBytes']/1e6:7.1f}"
    )
