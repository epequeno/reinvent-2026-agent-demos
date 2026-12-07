# One query, three engines

The same SQL against the same Parquet files, run five times on:

- local DuckDB (the workstation's disk, warm cache),
- Amazon Athena engine version 3, and
- Amazon Athena powered by DuckDB (preview).

Dataset: TPC-H SF1, 147 MB of Parquet (`lineitem` 143 MB, `part` 4 MB). Queries: TPC-H Q6
(filtered scan and aggregation) and Q17 (join plus correlated subquery).

## Results (median of five)

| Query | Local DuckDB | Athena v3 engine / wall | Athena DuckDB engine / wall | v3 scanned / cost | DuckDB scanned / cost |
|---|---|---|---|---|---|
| Q6 | 20.9 ms | 2,695 / 3,839 ms | 973 / 2,195 ms | 37.8 MB / $0.000189 | 37.5 MB / $0.000187 |
| Q17 | 29.4 ms | 3,632 / 4,962 ms | 1,356 / 2,666 ms | 44.2 MB / $0.000221 | 66.8 MB / $0.000334 |

Engine time is Athena's `EngineExecutionTimeInMillis`; wall is the client's start-to-finish time,
including queueing. Cost is scanned bytes at $5/TB.

- Q6: DuckDB 2.8x faster on engine time, 1.75x on wall. Scanned bytes are 0.8% lower.
- Q17: DuckDB 2.7x faster on engine time, 1.86x on wall. Scanned bytes are **51% higher**, so the
  query would cost 51% more.
- Local DuckDB is about 46x faster than the preview engine on engine time; 91x to 105x on wall time,
  which includes Athena's queueing. It reads local files with no network or scheduling, so it is not
  an apples-to-apples Athena comparison.

The "up to 50% cheaper on queries of 100 GB or more" claim is not reproduced here. SF1 is far below
that threshold; at this size the scanned bytes decide cost, and the engine's scan plan can go either
way. The "up to 2x faster" claim is directionally reproduced for both queries.

## Environment

- Local: Intel Core i9-14900KF, 32 CPUs, 30 GiB RAM, DuckDB 2.0.1, Python 3.13, Linux 7.0.
- Athena: `us-east-1`, workgroup `primary` (engine v3) and `eap-duckdb-bench` (DuckDB preview).
- Result reuse disabled; the same five runs per engine and query; first local run is a warm-up.
- Query text: `queries/q6.sql` and `queries/q17.sql`; the local runner uses the same text with the
  catalog qualifier removed.

## Reproduce

```bash
export BENCH_BUCKET=your-bucket
export BENCH_PROFILE=personal
export BENCH_REGION=us-east-1

./setup.sh                     # bucket, DuckDB workgroup, TPC-H SF1, Glue tables
uv run --with duckdb python local_runs.py
uv run --with boto3 python athena_runs.py
python summary.py
./cleanup.sh                   # workgroup, database, bucket
```

`setup.sh` generates the data with DuckDB's `tpch` extension, uploads it to
`s3://$BENCH_BUCKET/tpch/sf1/`, and creates the external tables in the Glue database
`eap_duckdb_bench`.

Raw runs are in `results/athena-runs.json` and `results/local-runs.json`; medians and costs in
`results/summary.json`; local hardware in `results/environment.txt`.

## What this does not show

- It does not test the 100 GB threshold or DuckDB Scales. SF1 is a small-query benchmark.
- It does not isolate engine time from Athena's queueing for the wall-clock numbers.
- It does not compare on identical hardware: the local run is a workstation; Athena is serverless.
- It does not test the agents' many-small-queries pattern directly. It tests the two query shapes
  that pattern produces.

At 37-67 MB scanned per query, Athena costs roughly $0.0002 per query. Hundreds of agent queries
still cost cents; the model tokens dominate. The data layer becomes the bill at scale, which is the
part AWS's 100 GB threshold names.
