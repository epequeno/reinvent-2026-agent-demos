#!/usr/bin/env python3
"""Generate TPC-H SF1 Parquet with DuckDB's tpch extension."""

from __future__ import annotations

from pathlib import Path

import duckdb

OUT = Path(__file__).parent / "data"
OUT.mkdir(exist_ok=True)

con = duckdb.connect()
con.execute("INSTALL tpch; LOAD tpch;")
con.execute("CALL dbgen(sf=1)")
for table in ("lineitem", "part"):
    target = OUT / f"{table}.parquet"
    con.execute(
        f"COPY {table} TO '{target}' (FORMAT PARQUET, COMPRESSION ZSTD)"
    )
    print(table, target, target.stat().st_size)
