#!/usr/bin/env bash
# Delete the benchmark workgroup, database, tables, and bucket contents.
set -euo pipefail
cd "$(dirname "$0")"

: "${BENCH_BUCKET:?set BENCH_BUCKET}"
PROFILE=${BENCH_PROFILE:-personal}
REGION=${BENCH_REGION:-us-east-1}
DUCK=${BENCH_WORKGROUP_DUCKDB:-eap-duckdb-bench}
BUCKET=$BENCH_BUCKET
AWS=(aws --profile "$PROFILE" --region "$REGION")

"${AWS[@]}" athena delete-work-group --work-group "$DUCK" --recursive 2>/dev/null || true
for table in lineitem part; do
  "${AWS[@]}" glue delete-table --database-name eap_duckdb_bench --name "$table" 2>/dev/null || true
done
"${AWS[@]}" glue delete-database --name eap_duckdb_bench 2>/dev/null || true
"${AWS[@]}" s3 rm "s3://$BUCKET" --recursive --quiet 2>/dev/null || true
"${AWS[@]}" s3api delete-bucket --bucket "$BUCKET" 2>/dev/null || true
echo "cleanup complete"
