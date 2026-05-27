from time import time_ns

from inmem import edges, nodes
from notagraphdb_graphdb import MockStrategy, MongoDBStrategy
from notagraphdb_graphdb.algebra.execution import ExecBuilder, ExecContext
from notagraphdb_graphdb.algebra.expression import key, lit
from notagraphdb_graphdb.algebra.query import Query
from notagraphdb_graphdb.algebra.types import NodeAndEdgeSet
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
        .shortest_path(
            start=(key("gender") == lit("female")) & (key("label") == lit("PERSON")),
            end=(key("name") == lit("FHNW")) & (key("label") == lit("ORGANISATION")),
            max_depth=None,
        )
        .project(target=NodeAndEdgeSet())
    )
    plan = q.build()
    plan.print_tree()

    exec_plan = ExecBuilder().build(algebra_node=plan)

    res = exec_plan.execute(ctx=ctx)

    end = time_ns()
    diff = end - start
    print(f"Run query: {diff / 1_000_000}ms")
    draw_png(res)
