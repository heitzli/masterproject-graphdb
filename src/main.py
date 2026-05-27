# from pathlib import Path

from time import perf_counter_ns, time_ns

from notagraphdb_graphdb import (
    MongoDBStrategy,
    NotAGraphDBGraphDB,
    PostgresStrategy,
)
from notagraphdb_graphdb.algebra.expression import dynamic, key, lit
from notagraphdb_graphdb.algebra.query import Direction, Query
from notagraphdb_graphdb.algebra.types import EdgeSet, NodeAndEdgeSet, NodeSet

"""
MATCH p = shortestPath((p1 {firstName: "Yang"})-[*]->(p2 {firstName: "Heinz"}))
RETURN p, length(p) as len
ORDER BY len
LIMIT 1
"""
q = (
    Query()
    .node_scan(
        node_table="nodes",
    )
    .edge_scan(
        edge_table="edges",
    )
    .build_graph()
    .filter(
        key("xname") == lit("University_of_Stuttgart"),
        target=NodeSet(),
    )
    .traverse(
        number_of_hops=1,
        direction="predecessor",
        filter=key("label") == lit("STUDYAT"),
        target=EdgeSet(),
    )
    .store(var_name="unibas", target=NodeSet())
    .traverse(
        number_of_hops=1,
        direction="successor",
        filter=key("label") == lit("WORKAT"),
        target=EdgeSet(),
    )
    .filter(key("xname") != lit("University_of_Stuttgart"), target=NodeSet())
    .store(var_name="a", target=NodeSet())
    .project(target=NodeSet(), stored_values=["a"], keys=["xname"])
)


# strat = MongoDBStrategy(host="localhost", port=27017)
strat = PostgresStrategy(host="localhost", port=5432, dbname="gdb")
con = NotAGraphDBGraphDB(connection=strat)

# XXX should we introduce a cursor abstraction?
start = perf_counter_ns()
res = con.execute(query=q)
result = list(res["nodes"])

# print(len(res))
# res = list(res["edges"])

# print(len(res))
print(len(result))
end = perf_counter_ns()
diff = end - start
print(f"Run query: {diff / 1_000_000}ms")
# print(type(res["nodes"]))
# for n in result:
# print(n)

con.close()
