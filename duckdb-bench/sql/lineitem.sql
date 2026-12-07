CREATE EXTERNAL TABLE IF NOT EXISTS eap_duckdb_bench.lineitem (
  l_orderkey bigint, l_partkey bigint, l_suppkey bigint, l_linenumber bigint,
  l_quantity decimal(15,2), l_extendedprice decimal(15,2), l_discount decimal(15,2), l_tax decimal(15,2),
  l_returnflag string, l_linestatus string, l_shipdate date, l_commitdate date, l_receiptdate date,
  l_shipinstruct string, l_shipmode string, l_comment string
) STORED AS PARQUET LOCATION 's3://eap-athena-bench-840965456460/tpch/sf1/lineitem/'
