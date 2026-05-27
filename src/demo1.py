from time import time_ns

from inmem import edges, nodes
from notagraphdb_graphdb import MockStrategy, MongoDBStrategy
from notagraphdb_graphdb.algebra.execution import ExecBuilder, ExecContext
from notagraphdb_graphdb.algebra.expression import key, lit
from notagraphdb_graphdb.algebra.query import Query
from notagraphdb_graphdb.algebra.types import (
    Direction,
    EdgeSet,
    NodeAndEdgeSet,
    NodeSet,
)
from utils import draw_png

if __name__ == "__main__":
    # strat = MockStrategy(nodes=nodes, edges=edges)
    strat = ctx = MongoDBStrategy(host="localhost", port=27017)
    ctx = ExecContext(strategy=strat)
    start = time_ns()
    q = (
        Query()
        .node_scan(node_table="nodes")
        .edge_scan(edge_table="edges")
        .build_graph()
        .filter(predicate=(key("name") == lit("Unibas")), target=NodeSet())
        .traverse(
            number_of_hops=1,
            direction="predecessor",
            filter=(key("label") == lit("WORKS_AT")),
            target=EdgeSet(),
        )
        .traverse(
            number_of_hops=1,
            direction="successor",
            filter=(key("label") == lit("WORKS_AT")),
            target=EdgeSet(),
        )
        .filter(predicate=(key("name") != lit("Unibas")), target=NodeSet())
        .project(target=NodeSet())
    )
    plan = q.build()
    plan.print_tree()

    exec_plan = ExecBuilder().build(algebra_node=plan)

    res = exec_plan.execute(ctx=ctx)

    end = time_ns()
    diff = end - start
    print(f"Run query: {diff / 1_000_000}ms")
    draw_png(res)
