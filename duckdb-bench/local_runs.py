#!/usr/bin/env python3
"""Run the two queries five times on local DuckDB over the same Parquet files."""

from __future__ import annotations

import json
import platform
import statistics
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)
QUERIES = {
    name: (ROOT / f"queries/{name}-local.sql").read_text() for name in ("q6", "q17")
}
RUNS = 5

con = duckdb.connect()
con.execute(
    f"CREATE VIEW lineitem AS SELECT * FROM read_parquet('{ROOT}/data/lineitem.parquet')"
)
con.execute(f"CREATE VIEW part AS SELECT * FROM read_parquet('{ROOT}/data/part.parquet')")

runs = []
for name, sql in QUERIES.items():
    con.execute(sql).fetchall()  # warm
    for attempt in range(RUNS):
        started = time.perf_counter()
        value = con.execute(sql).fetchall()
        wall_ms = round((time.perf_counter() - started) * 1000, 1)
        runs.append(
            {
                "engine": "local",
                "query": name,
                "attempt": attempt,
                "wallMs": wall_ms,
                "value": str(value[0][0]),
            }
        )
        print("local", name, attempt, wall_ms)

(RESULTS / "local-runs.json").write_text(
    json.dumps(
        {
            "environment": {
                "duckdb": duckdb.__version__,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "processor": platform.processor(),
            },
            "runs": runs,
        },
        indent=2,
    )
    + "\n"
)

print("\nmedians")
for name in QUERIES:
    times = [r["wallMs"] for r in runs if r["query"] == name]
    print(name, statistics.median(times), "ms")
