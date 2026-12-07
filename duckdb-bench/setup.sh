#!/usr/bin/env bash
# Create the benchmark bucket and DuckDB workgroup, upload TPC-H SF1, and create the tables.
set -euo pipefail
cd "$(dirname "$0")"

: "${BENCH_BUCKET:?set BENCH_BUCKET to an S3 bucket you own in the region}"
PROFILE=${BENCH_PROFILE:-personal}
REGION=${BENCH_REGION:-us-east-1}
V3=${BENCH_WORKGROUP_V3:-primary}
DUCK=${BENCH_WORKGROUP_DUCKDB:-eap-duckdb-bench}
BUCKET=$BENCH_BUCKET
DB=eap_duckdb_bench
AWS=(aws --profile "$PROFILE" --region "$REGION")

if ! "${AWS[@]}" s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  "${AWS[@]}" s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
fi
"${AWS[@]}" s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
"${AWS[@]}" s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" \
  --lifecycle-configuration '{"Rules":[{"ID":"expire-bench","Status":"Enabled","Filter":{"Prefix":""},"Expiration":{"Days":7}}]}'

if ! "${AWS[@]}" athena get-work-group --work-group "$DUCK" >/dev/null 2>&1; then
  "${AWS[@]}" athena create-work-group --name "$DUCK" \
    --configuration '{"EngineVersion":{"SelectedEngineVersion":"DuckDB"},"PublishCloudWatchMetricsEnabled":false}'
fi

if [ ! -f data/lineitem.parquet ] || [ ! -f data/part.parquet ]; then
  uv run --with duckdb python generate.py
fi

"${AWS[@]}" s3 cp data/lineitem.parquet "s3://$BUCKET/tpch/sf1/lineitem/lineitem.parquet" --only-show-errors
"${AWS[@]}" s3 cp data/part.parquet "s3://$BUCKET/tpch/sf1/part/part.parquet" --only-show-errors

runq() {
  local q="$1" qid state
  qid=$("${AWS[@]}" athena start-query-execution --work-group "$V3" --query-string "$q" \
    --result-configuration "OutputLocation=s3://$BUCKET/athena-results/" \
    --query QueryExecutionId --output text)
  for _ in $(seq 1 60); do
    state=$("${AWS[@]}" athena get-query-execution --query-execution-id "$qid" \
      --query 'QueryExecution.Status.State' --output text)
    [ "$state" = "SUCCEEDED" ] && return 0
    if [ "$state" = "FAILED" ] || [ "$state" = "CANCELLED" ]; then
      "${AWS[@]}" athena get-query-execution --query-execution-id "$qid" \
        --query 'QueryExecution.Status.StateChangeReason' --output text >&2
      return 1
    fi
    sleep 2
  done
  echo "query timed out: $qid" >&2
  return 1
}

runq 'CREATE DATABASE IF NOT EXISTS eap_duckdb_bench'
runq "$(cat sql/lineitem.sql)"
runq "$(cat sql/part.sql)"
echo "setup complete: s3://$BUCKET/tpch/sf1, workgroups $V3 (v3) and $DUCK (DuckDB)"
