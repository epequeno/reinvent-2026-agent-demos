CREATE EXTERNAL TABLE IF NOT EXISTS eap_duckdb_bench.part (
  p_partkey bigint, p_name string, p_mfgr string, p_brand string, p_type string,
  p_size int, p_container string, p_retailprice decimal(15,2), p_comment string
) STORED AS PARQUET LOCATION 's3://eap-athena-bench-840965456460/tpch/sf1/part/'
