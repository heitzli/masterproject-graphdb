from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from .expression import Expr
from .graph_algebra import (
    AlgebraNode,
    BuildGraph,
    Count,
    Degree,
    EdgeProjection,
    Labels,
    NodeAndEdgeProjection,
    NodeProjection,
    ScanEdges,
    ScanNodes,
    Selection,
    ShortestPath,
    Store,
    Traverse,
)
from .types import Direction, EdgeSet, NodeAndEdgeSet, NodeSet


@dataclass(frozen=True)
class Query:
    node_source: tuple[str, str] | None = None  # TODO use named tuple or dataclass?
    edge_source: tuple[str, str] | None = None
    _build_graph_flag: bool = False
    _graph_stats_query: bool = False
    ops: tuple[Any, ...] = ()

    def node_scan(
        self, node_table: str = "nodes", sub_graph_expr: Expr | None = None
    ) -> Query:
        return replace(self, node_source=("node_scan", node_table, sub_graph_expr))

    def edge_scan(
        self, edge_table: str = "edges", sub_graph_expr: Expr | None = None
    ) -> Query:
        return replace(self, edge_source=("edge_scan", edge_table, sub_graph_expr))

    def build_graph(self) -> Query:
        if not self.node_source or not self.edge_source:
            raise ValueError("Node and Edge Scan needed to build graph")
        return replace(self, _build_graph_flag=True)

    def filter(self, predicate: Expr, target: NodeSet | EdgeSet | None = None) -> Query:
        return replace(self, ops=self.ops + (("filter", predicate, target),))

    def project(
        self,
        target: NodeSet | EdgeSet | NodeAndEdgeSet,
        keys: list[str] | tuple[list[str, str]] = [],
        stored_values: list[str] = [],
    ) -> Query:
        if isinstance(target, NodeAndEdgeSet) and not keys:
            # FIXME find a cleaner way
            keys = ([], [])
        return replace(self, ops=self.ops + (("project", target, keys, stored_values),))

    def traverse(
        self,
        number_of_hops: int = 1,
        direction: Literal["successor", "predecessor"] = "successor",
        filter: Expr | None = None,
        target: NodeSet | EdgeSet | None = None,
    ):
        return replace(
            self,
            ops=self.ops + (("traverse", number_of_hops, direction, filter, target),),
        )

    # XXX technically a filter with target NodeSet but separate it for simplicity in the moment
    def degree(self, direction: Direction, operation: str, count: int) -> Query:
        return replace(self, ops=self.ops + (("degree", direction, operation, count),))

    def shortest_path(
        self, start: Expr, end: Expr, max_depth: int | None = None
    ) -> Query:
        return replace(self, ops=self.ops + (("shortest_path", start, end, max_depth),))

    def store(self, var_name: str, target: NodeSet | EdgeSet | NodeAndEdgeSet) -> Query:
        return replace(
            self, ops=self.ops + (("store_intermediate_result", var_name, target),)
        )

    # TODO for simplicitly add count nodes, edges and lables here as functions. In the future add f.e. general aggregation etc

    def count(self, target: NodeSet | EdgeSet) -> Query:
        return replace(
            self, _graph_stats_query=True, ops=self.ops + (("count", target),)
        )

    def labels(self, target: NodeSet | EdgeSet) -> Query:
        return replace(
            self, _graph_stats_query=True, ops=self.ops + (("labels", target),)
        )

    def build(self) -> AlgebraNode:
        return AlgebraBuilder().build(self)


# TODO: at the moment no algebratree optimizations. Just build in order received
class AlgebraBuilder:
    def build(self, query: Query) -> AlgebraNode:
        if not (query.node_source or query.edge_source or query._graph_stats_query):
            raise ValueError("Query has no source")

        node = self._build_root(query=query)

        # pending_projection = None

        for op, *arg in query.ops:
            if op == "filter":
                node = Selection(predicate=arg[0], target_type=arg[1], child=node)
            elif op == "traverse":
                hops = arg[0]
                direction = arg[1]
                filter_expr = arg[2]
                target = arg[3]
                if filter_expr is not None and not target:
                    raise Exception
                for i in range(0, hops):
                    node = Traverse(
                        child=node,
                        direction=direction,
                        filter=filter_expr,
                        target=target,
                    )
            elif op == "project":
                match arg[0]:
                    case NodeSet():
                        node = NodeProjection(
                            child=node, keys=arg[1], stored_values=arg[2]
                        )
                    case EdgeSet():
                        node = EdgeProjection(
                            child=node, keys=arg[1], stored_values=arg[2]
                        )
                    case NodeAndEdgeSet():
                        node = NodeAndEdgeProjection(
                            child=node, keys=arg[1], stored_values=arg[2]
                        )
                    case _:
                        raise ValueError("Unknown projection type")

            elif op == "degree":
                direction = arg[0]
                operation = arg[1]
                count = arg[2]
                node = Degree(
                    child=node, direction=direction, operation=operation, count=count
                )

            elif op == "shortest_path":
                start = arg[0]
                end = arg[1]
                max_depth = arg[2]
                node = ShortestPath(
                    child=node, start=start, end=end, max_depth=max_depth
                )
            elif op == "store_intermediate_result":
                var_name = arg[0]
                target = arg[1]
                node = Store(child=node, var_name=var_name, target=target)
            elif op == "labels":
                # XXX currently handled in build root
                pass
            elif op == "count":
                # XXX currently handled in build root
                pass
        return node

    def _build_root(self, query: Query) -> AlgebraNode:
        node_scan = None
        edge_scan = None

        if query.node_source:
            if query.node_source[2] is None:
                node_scan = ScanNodes(table=query.node_source[1])
            else:
                node_scan = ScanNodes(
                    table=query.node_source[1], filter=query.node_source[2]
                )

        if query.edge_source:
            if query.edge_source[2] is None:
                edge_scan = ScanEdges(table=query.edge_source[1])
            else:
                edge_scan = ScanEdges(
                    table=query.edge_source[1], filter=query.edge_source[2]
                )

        if query._build_graph_flag:
            if not (node_scan and edge_scan):
                raise ValueError("Nodes and Edges are required to build a Graph")
            return BuildGraph(nodes=node_scan, edges=edge_scan)
        if query._graph_stats_query:
            op, target = query.ops[0]
            if op == "count":
                return Count(target=target)
            if op == "labels":
                return Labels(target=target)
        else:
            root = (
                node_scan or edge_scan
            )  # FIXME nodes preferred over edges if no graphbuilding, rethink this, maybe add a algebra node to cover that case

        return root
