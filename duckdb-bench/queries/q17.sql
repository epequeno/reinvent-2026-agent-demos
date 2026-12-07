SELECT sum(l_extendedprice) / 7.0 AS avg_yearly
FROM eap_duckdb_bench.lineitem l, eap_duckdb_bench.part p
WHERE p.p_partkey = l.l_partkey
  AND p.p_brand = 'Brand#23'
  AND p.p_container = 'MED BOX'
  AND l.l_quantity < (
      SELECT 0.2 * avg(l2.l_quantity)
      FROM eap_duckdb_bench.lineitem l2
      WHERE l2.l_partkey = p.p_partkey
  )
