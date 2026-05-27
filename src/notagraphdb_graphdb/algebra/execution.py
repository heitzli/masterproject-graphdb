from abc import ABC, abstractmethod
from typing import Any, Iterator, Literal

from bidict import bidict
from graphblas import Matrix, Vector, binary, indexunary, monoid, replace, semiring
from graphblas.dtypes import BOOL, INT8, INT64

from notagraphdb_graphdb_rust import map_edges

from ..connections import DBStrategy
from .expression import Expr, key, lit
from .graph_algebra import (
    AlgebraNode,
    BuildGraph,
    Count,
    Degree,
    EdgeProjection,
    Labels,
    NodeAndEdgeProjection,
    NodeAndEdgeSet,
    NodeProjection,
    ScanEdges,
    ScanNodes,
    Selection,
    ShortestPath,
    Store,
    Traverse,
)
from .types import Direction, EdgeSet, NodeSet

# from .utils import time_block, timeit

# TODO: think about exec context: should it for all be a shared object or should each exec step return an imutable object
# that represents the current state: e.g relevant edge_ids, etc and in exec context only keep things that dont change
# during the execution of a query such as the strategy, id_map, the full graph which is read only etc


# Idea, what if during a query a separate sparse matrix is built that for the duration of the query builds a subgraph of
# all that is relevant for that query. From there then start to pick, filter join information.


class ExecContext:
    def __init__(self, strategy: DBStrategy):
        self.strategy = strategy
        self.id_map: bidict = bidict()
        # TODO when filtering incrementally reduce and use the remaining edges as relevant?
        self.edge_id_to_coords: dict[int, tuple[int, int]] = dict()
        self.relevant_edge_ids: set = set()
        self.graph: Matrix | None = None
        self.reached_vec: Vector | None = None  # TODO naming
        self.relevant_nodes: Vector | None = None
        self.relevant_edges: Matrix | None = None
        self.intermediate_results: dict[str, Any] = dict()
        self.query_cache: dict[str, list[Any]] = dict()

    @staticmethod
    def _make_cache_key(table: str, projection: list[str], filter: Expr | None) -> int:
        proj_tuple = tuple(sorted(projection)) if projection else None
        return hash((table, proj_tuple, filter))

    # Future TODO: maybe use something like lru caching such that it does not grow forever
    # Or add smth like ttl to cache entries
    def _cache_result(
        self, table: str, projection: list[str], filter: Expr | None, result: list[Any]
    ) -> int:
        key = self._make_cache_key(table=table, projection=projection, filter=filter)
        self.query_cache[key] = result
        return key

    def _check_cache(
        self, table: str, projection: list[str], filter: Expr | None
    ) -> tuple[list[Any] | None, int]:
        key = self._make_cache_key(table=table, projection=projection, filter=filter)

        return self.query_cache.get(key, None), key

    # @timeit
    def cached_scan(
        self, table: str, projection: list[str], filter: Expr | None = None
    ) -> tuple[list[Any], int]:
        result, key = self._check_cache(
            table=table, projection=projection, filter=filter
        )
        if result is not None:
            # print("Cache hit:)")
            return result, key
        if filter is not None:
            result = self.strategy.filter_scan(
                table=table,
                filter=filter.materialize(
                    ctx_intermediate_results=self.intermediate_results
                ),
                projection=projection,
            )
        else:
            result = self.strategy.table_scan(table=table, projection=projection)
        # if res is iter but normally should not be the case unless is final projection
        # XXX dont cache! or find sophisticated way to cache an iterator:)
        if hasattr(result, "__iter__") and not isinstance(result, (list, tuple)):
            # result = list(result)
            return result, None

        key = self._cache_result(
            table=table, projection=projection, filter=filter, result=result
        )
        return result, key


class ExecNode(ABC):
    @abstractmethod
    def execute(self, ctx: ExecContext):
        pass


class NodeScanExec(ExecNode):
    def __init__(self, node_table: str = "nodes", filter: Expr | None = None):
        self.node_table = node_table
        self.filter = filter

    def execute(
        self, ctx: ExecContext, filter: Expr | None = None
    ) -> list[dict[str, Any]]:
        # TODO: why are there two ways to pass a filter?
        if filter is not None:
            nodes, _ = ctx.cached_scan(
                table=self.node_table, projection=["_id"], filter=filter
            )
        elif self.filter is not None:
            nodes, _ = ctx.cached_scan(
                table=self.node_table, projection=["_id"], filter=self.filter
            )

        else:
            nodes, _ = ctx.cached_scan(table=self.node_table, projection=["_id"])
        return nodes


class EdgeScanExec(ExecNode):
    def __init__(self, edge_table: str = "edges", filter: Expr | None = None):
        self.edge_table = edge_table
        self.filter = filter

    def execute(
        self, ctx: ExecContext, filter: Expr | None = None
    ) -> list[dict[str, Any]]:
        if filter is not None:
            edges, _ = ctx.cached_scan(
                table=self.edge_table,
                projection=["_id", "_src", "_dest"],
                filter=filter,
            )

        elif self.filter is not None:
            edges, _ = ctx.cached_scan(
                table=self.edge_table,
                projection=["_id", "_src", "_dest"],
                filter=self.filter,
            )
        else:
            edges, _ = ctx.cached_scan(
                table=self.edge_table,
                projection=["_id", "_src", "_dest"],
            )
        return edges


class BuildGraphExec(ExecNode):
    def __init__(self, node_exec: NodeScanExec, edge_exec: EdgeScanExec):
        self.node_exec = node_exec
        self.edge_exec = edge_exec

    # @timeit
    def execute(self, ctx) -> Matrix:
        # XXX maybe use threads at some point
        nodes = self.node_exec.execute(ctx=ctx)
        edges = self.edge_exec.execute(ctx=ctx)

        for index, value in enumerate(nodes):
            ctx.id_map[value["_id"]] = index
        n = index + 1
        ctx.relevant_edges = Matrix(dtype=BOOL, nrows=n, ncols=n)
        ctx.reached_vec = Vector(BOOL, size=n)
        ctx.relevant_nodes = Vector(BOOL, size=n)
        ctx.relevant_nodes[:] << True
        ctx.reached_vec << ctx.relevant_nodes.dup()

        rows = []
        columns = []
        rows, columns, edge_id_to_coords, relevant_edge_ids = map_edges(
            edges, dict(ctx.id_map)
        )
        ctx.edge_id_to_coords = edge_id_to_coords
        ctx.relevant_edge_ids = set(relevant_edge_ids)
        ctx.graph = Matrix.from_coo(
            rows=rows, columns=columns, dtype=BOOL, nrows=n, ncols=n
        )
        ctx.relevant_edges << ctx.graph.dup()
        return (ctx.reached_vec.dup(), ctx.relevant_edge_ids.copy())


class SelectionExec(ExecNode):
    def __init__(
        self,
        predicate: Expr,
        child_exec: ExecNode,
        target: NodeSet | EdgeSet | None = None,
    ):
        self.predicate = predicate
        self.child = child_exec
        self.target = target

    # @timeit
    def execute(self, ctx: ExecContext) -> Vector | set[int] | list[int]:
        # TODO check this case properly again!
        if isinstance(self.child, (NodeScanExec, EdgeScanExec)):
            res: list = self.child.execute(
                ctx=ctx,
                filter=self.predicate.materialize(
                    ctx_intermediate_results=ctx.intermediate_results
                ),
            )
            return res
        if isinstance(
            self.child,
            (SelectionExec, ProjectionExec, BuildGraphExec, TraverseExec, StoreExec),
        ):
            _ = self.child.execute(ctx=ctx)
            return self._apply_mask(ctx=ctx)
        else:
            raise Exception

    # @timeit
    def _apply_mask(self, ctx: ExecContext) -> Vector | set[int]:
        if not self.target:
            raise ValueError("Target needed for filter")
        if isinstance(self.target, NodeSet):
            relevant, _ = ctx.cached_scan(
                table="nodes", projection=["_id"], filter=self.predicate
            )  # FIXME the table should be retrieved from somewhere, maybe ctx?
            relevant_ids = [e.get("_id") for e in relevant]
            relevant_matrix_indexes = [ctx.id_map.get(e) for e in relevant_ids]
            # XXX can only narrow down but not expand with this way
            t = Vector(dtype=BOOL, size=ctx.relevant_nodes.size)
            if relevant_ids:
                t[relevant_matrix_indexes] << True

            ctx.relevant_nodes << binary.land(ctx.relevant_nodes & t)
            ctx.reached_vec << binary.land(ctx.relevant_nodes & ctx.reached_vec)
            return (ctx.reached_vec.dup(), list(ctx.relevant_edge_ids.copy()))

        if isinstance(self.target, EdgeSet):
            # with time_block("Selection Retrieving Edges"):
            # TODO caching here as in traversal, maybe extract duplicate code
            relevant, cache_key = ctx.cached_scan(
                table="edges", projection=["_id"], filter=self.predicate
            )

            rows = []
            cols = []
            relevant_e_ids = set()
            relevant_e_ids_cache_key = str(cache_key) + "selection_relevant_edges"
            row_col_cache_key = str(cache_key) + "selection_row_col"
            if ctx.query_cache.get(relevant_e_ids_cache_key, None) is None:
                # with time_block(name="Selection Mapping Edgeset"):
                coords_get = ctx.edge_id_to_coords.get
                for e in relevant:
                    e_id = e["_id"]
                    coords = coords_get(e_id)
                    relevant_e_ids.add(e_id)
                    if coords is not None:
                        rows.append(coords[0])
                        cols.append(coords[1])
                ctx.relevant_edge_ids = relevant_e_ids
                ctx.query_cache[relevant_e_ids_cache_key] = relevant_e_ids
                ctx.query_cache[row_col_cache_key] = (rows, cols)
            else:
                relevant_e_ids = ctx.query_cache.get(relevant_e_ids_cache_key)
                rows, cols = ctx.query_cache.get(row_col_cache_key)
                ctx.relevant_edge_ids = relevant_e_ids

            if rows:
                mask_matrix_cache_key = str(cache_key) + "selection_mask"
                if ctx.query_cache.get(mask_matrix_cache_key, None) is None:
                    filtered = Matrix.from_coo(
                        rows=rows,
                        columns=cols,
                        values=True,
                        dtype=BOOL,
                        nrows=ctx.relevant_edges.nrows,
                        ncols=ctx.relevant_edges.ncols,
                    )
                    ctx.query_cache[mask_matrix_cache_key] = filtered
                else:
                    filtered = ctx.query_cache.get(mask_matrix_cache_key)
                ctx.relevant_edges << binary.land(ctx.relevant_edges & filtered)
            else:
                ctx.relevant_edges.clear()

            return (ctx.reached_vec.dup(), list(ctx.relevant_edge_ids.copy()))


# REMINDER Why transpose: Intuitively -> Retrieve the values that are being pointed at from the relevant points
class TraverseExec(ExecNode):
    def __init__(
        self,
        child_exec: ExecNode,
        direction: Literal["successor", "predecessor"],
        filter: Expr | None,
        target: NodeSet | EdgeSet | None,
    ):
        self.child_exec = child_exec
        self.direction = direction
        self.filter = filter
        self.target = target

    # @timeit
    def execute(self, ctx: ExecContext) -> Vector:
        # TODO clean up this mess
        # TODO how to keep track of which edges contributed to a traversal step
        rel_edges_ids = []
        _ = self.child_exec.execute(ctx=ctx)
        if self.filter is None:
            masked_matrix = ctx.graph.dup(mask=ctx.relevant_edges.S)
            ctx.reached_vec << binary.land(ctx.reached_vec & ctx.relevant_nodes)
            if self.direction == "successor":
                ctx.reached_vec << semiring.lor_land(masked_matrix.T @ ctx.reached_vec)
            if self.direction == "predecessor":
                ctx.reached_vec << semiring.lor_land(masked_matrix @ ctx.reached_vec)
            ctx.relevant_nodes << ctx.reached_vec

        if self.filter is not None and self.target:
            match self.target:
                case NodeSet():
                    # TODO is this really needed? .filter() has the wanted semantics should this filter before or after the hop?
                    pass
                case EdgeSet():
                    rel_edges_ids, cache_key = ctx.cached_scan(
                        table="edges", projection=["_id"], filter=self.filter
                    )
                    # TODO: deduplicate code
                    rows = []
                    cols = []
                    # with time_block("coords transformations"):
                    # TODO cache this and lookup if previous query cachehits! or move to rust, or both
                    row_col_cached = str(cache_key) + "traverse_row_col"
                    if not ctx.query_cache.get(row_col_cached, None):
                        coords_get = ctx.edge_id_to_coords.get
                        rel_edges_ids = [e["_id"] for e in rel_edges_ids]
                        for e in rel_edges_ids:
                            coords = coords_get(e)
                            if coords is not None:
                                rows.append(coords[0])
                                cols.append(coords[1])
                        ctx.query_cache[row_col_cached] = (rows, cols)
                    else:
                        rows, cols = ctx.query_cache.get(row_col_cached)

                    if rows:
                        # with time_block("recreate matrix"):
                        mask_matrix_cached = str(cache_key) + "traverse_mask_matrix"
                        if ctx.query_cache.get(mask_matrix_cached, None) is None:
                            filtered = Matrix.from_coo(
                                rows=rows,
                                columns=cols,
                                values=True,
                                dtype=BOOL,
                                nrows=ctx.relevant_edges.nrows,
                                ncols=ctx.relevant_edges.ncols,
                            )
                            masked_matrix = ctx.graph.dup(mask=filtered)
                            ctx.query_cache[mask_matrix_cached] = masked_matrix

                        else:
                            masked_matrix = ctx.query_cache.get(mask_matrix_cached)
                        ctx.reached_vec << binary.land(
                            ctx.reached_vec & ctx.relevant_nodes
                        )
                        if self.direction == "successor":
                            ctx.reached_vec << semiring.lor_land(
                                masked_matrix.T @ ctx.reached_vec
                            )
                        if self.direction == "predecessor":
                            ctx.reached_vec << semiring.lor_land(
                                masked_matrix @ ctx.reached_vec
                            )
                        ctx.relevant_nodes << ctx.reached_vec
                    else:
                        ctx.reached_vec.clear()
        if rel_edges_ids:
            ctx.relevant_edge_ids = rel_edges_ids
        return (ctx.reached_vec.dup(), list(ctx.relevant_edge_ids.copy()))


class ProjectionExec(ExecNode):
    def __init__(
        self,
        child_exec: ExecNode,
        target: NodeSet | EdgeSet | NodeAndEdgeSet | tuple[NodeSet, EdgeSet],
        keys: list[str] | tuple[list[str], list[str]],
        stored_values: list[str],
    ):
        if not isinstance(target, (NodeSet, EdgeSet, NodeAndEdgeSet)):
            if isinstance(target, tuple):
                if not isinstance(target[0], NodeSet) or not isinstance(
                    target[1], EdgeSet
                ):
                    raise ValueError(
                        "Wrong target type for projection."
                    )  # TODO: custom errors? better messagees
        self.child_exec = child_exec
        self.target = target
        self.keys = keys
        self.stored_values = stored_values

    # @timeit
    def execute(self, ctx: ExecContext) -> dict[str, Iterator]:
        self.child_exec.execute(ctx=ctx)
        id_list = []
        res = {"nodes": [], "edges": []}
        match self.target:
            case NodeSet():
                # if ctx.graph is not None:
                # FIXME relies on graph existing! support if graph not exist
                for k in self.stored_values:
                    res_type, val = ctx.intermediate_results[k]
                    if res_type == "nodes":
                        id_list.extend(val)
                predicate = key("_id") >> lit(id_list)
                # XXX maybe in the future caching over different queries not just within query:)
                nodes = ctx.strategy.filter_scan(
                    table="nodes",
                    projection=self.keys,
                    filter=predicate.materialize(
                        ctx_intermediate_results=ctx.intermediate_results
                    ),
                    return_iterator=True,
                )
                res["nodes"] = nodes
                return res
            case EdgeSet():
                # if ctx.graph is not None:
                # FIXME need to handle case where graph does not exist only edgeset
                result_var_ids = []
                for k in self.stored_values:
                    res_type, val = ctx.intermediate_results[k]
                    if res_type == "edges":
                        result_var_ids.extend(val)
                edge_predicate = key("_id") >> lit(result_var_ids)
                edges = ctx.strategy.filter_scan(
                    table="edges",
                    projection=self.keys,
                    filter=edge_predicate.materialize(
                        ctx_intermediate_results=ctx.intermediate_results
                    ),
                    return_iterator=True,
                )
                res["edges"] = edges
                return res

            case NodeAndEdgeSet():
                # FIXME keep reached vec none until atleast one traversal was made
                node_ids = []
                edge_ids = []
                for k in self.stored_values:
                    res_type, val = ctx.intermediate_results[k]
                    if res_type == "nodes":
                        node_ids.extend(val)
                    elif res_type == "edges":
                        edge_ids.extend(val)
                    elif res_type == "nodesandedges":
                        node_ids.extend(val.get("nodes"))
                        edge_ids.extend(val.get("edges"))

                predicate = key("_id") >> lit(node_ids)

                nodes = ctx.strategy.filter_scan(
                    table="nodes",
                    projection=self.keys[0],
                    filter=predicate.materialize(
                        ctx_intermediate_results=ctx.intermediate_results
                    ),
                    return_iterator=True,
                )

                id_set = set(node_ids)
                # BUG this does not do what it intends to do for some queries, for example when doing a traverse and
                # then storing nodes and edges. But it works for shortest path. It might work if the initiator of the
                # traverse is also in the set but then it will also return false positives
                final_edge_ids = [
                    e_id
                    for e_id in edge_ids
                    if ctx.id_map.inv[ctx.edge_id_to_coords[e_id][0]] in id_set
                    and ctx.id_map.inv[ctx.edge_id_to_coords[e_id][1]] in id_set
                ]

                if final_edge_ids:
                    edge_predicate = key("_id") >> lit(final_edge_ids)
                    edges = ctx.strategy.filter_scan(
                        table="edges",
                        projection=self.keys[1],
                        filter=edge_predicate.materialize(
                            ctx_intermediate_results=ctx.intermediate_results
                        ),
                        return_iterator=True,
                    )
                else:
                    edges = []

                res["nodes"] = nodes
                res["edges"] = edges
                return res


# BUG this is wrong! this does not take into consideration parallel edges
class DegreeExec(ExecNode):
    def __init__(
        self, child_exec: ExecNode, direction: Direction, operation: str, count: int
    ):
        self.child_exec = child_exec
        self.direction = direction
        self.operation = operation
        self.count = count

    def execute(self, ctx: ExecContext):
        _ = self.child_exec.execute(ctx=ctx)
        int_matrix = Matrix(dtype=INT8, nrows=ctx.graph.nrows, ncols=ctx.graph.ncols)
        int_matrix << ctx.graph.dup(dtype=INT8)
        match self.direction:
            case Direction.IN:
                in_degree = Vector(dtype=INT64, size=ctx.graph.nrows)
                in_degree << int_matrix.reduce_columnwise(op=monoid.plus)
                in_degree << in_degree.select(self.operation, self.count)
                return in_degree

            case Direction.OUT:
                out_degree = Vector(dtype=INT64, size=ctx.graph.nrows)
                out_degree << int_matrix.reduce_rowwise(op=monoid.plus)
                out_degree << out_degree.select(self.operation, self.count)
                return out_degree

            case Direction.BOTH:
                in_degree = Vector(dtype=INT64, size=ctx.graph.nrows)
                in_degree << int_matrix.reduce_columnwise(op=monoid.plus)

                out_degree = Vector(dtype=INT64, size=ctx.graph.nrows)
                out_degree << int_matrix.reduce_rowwise(op=monoid.plus)

                degree = Vector(dtype=INT64, size=ctx.graph.nrows)
                degree << binary.plus(in_degree | out_degree)
                degree << degree.select(self.operation, self.count)
                return degree
        raise Exception("Degree direction must be IN, OUT or BOTH")


# TODO how to return result and process later
class ShortesPathExec(ExecNode):
    def __init__(
        self, child_exec: ExecNode, start: Expr, end: Expr, max_depth: int | None
    ):
        self.child_exec = child_exec
        self.start = start
        self.end = end
        self.max_depth = max_depth

    # TODO figure out how to get multiple paths

    def execute(self, ctx: ExecContext):
        _ = self.child_exec.execute(ctx=ctx)
        start, _ = ctx.cached_scan(table="nodes", projection=["_id"], filter=self.start)
        get_id = ctx.id_map.get
        get_id_inv = ctx.id_map.inv.get
        start_indexes = [get_id(n["_id"]) for n in start]

        end, _ = ctx.cached_scan(table="nodes", projection=["_id"], filter=self.end)
        end_indexes = [get_id(n["_id"]) for n in end]

        if not start_indexes or not end_indexes:
            raise Exception("Start or target not found")

        if overlap := set(start_indexes).intersection(set(end_indexes)):
            # return directly if node in start and end set
            # TODO need to create a general result type which specifies what the result is and then contains the result
            # f.e scalar result with scalar, of shortestpath result with its repr, node_set if only nodes etc
            return [overlap.pop()]

        n = ctx.graph.nrows
        v = Vector(INT64, size=n, name="bfs_parent")
        q = Vector(INT64, size=n, name="q")
        g = Vector(BOOL, size=n, name="targets")
        intersection = Vector(BOOL, size=n, name="intersect")
        # XXX check if there is a more idiomatic way
        g[end_indexes] << True
        # intersection[end_indexes] << True
        for index in start_indexes:
            v[index] << index
            q[index] << index

        min_first = semiring.min_first[v.dtype]
        index = indexunary.index[v.dtype]

        if self.max_depth is None or self.max_depth > ctx.graph.nrows:
            cut_off = ctx.graph.nrows
        else:
            cut_off = self.max_depth + 1
        # M = ctx.graph.dup(dtype=INT64)
        for i in range(1, cut_off):
            # XXX need V x M since min_first!
            q(~v.S, replace) << min_first(q @ ctx.graph)
            if q.nvals == 0:
                break
            v(q.S) << q
            intersection << binary.land(q & g)
            if intersection.nvals > 0:
                break
            q << index(q)

        # XXX detect if not found
        if (i + 1 == cut_off and intersection.nvals == 0) or q.nvals == 0:
            path = []
        else:
            targets_reached = []
            for val in intersection:
                targets_reached.append(int(val))
            path = []
            # TODO how to deal when multiple paths? list of lists?
            # TODO what if i have multiple parents?
            # could return for each reached target the path, but does not solve the problem if multiple parents exist
            val = targets_reached[0]
            path.append(val)
            while val not in start_indexes:
                val = v[val].value
                path.append(val)
            path.reverse()
        ctx.relevant_nodes.clear()
        ctx.reached_vec.clear()
        if path:
            ctx.reached_vec[path] << True
            ctx.relevant_nodes[path] << True

        # TODO think about if want to store combined value of src, dest to enable IN queries
        path_edges = list(zip(path[:-1], path[1:]))
        from_edges = [get_id_inv(src) for src, _ in path_edges]
        to_edges = [get_id_inv(dest) for _, dest in path_edges]

        edge_predicates = [
            (key("_src") == src) & (key("_dest") == dest)
            for src, dest in zip(from_edges, to_edges)
        ]

        combined_filter = edge_predicates[0]
        for pred in edge_predicates[1:]:
            combined_filter = combined_filter | pred

        edge_ids, _ = ctx.cached_scan(
            table="edges",
            projection=["_id"],
            filter=combined_filter,
        )

        ctx.relevant_edge_ids = {e.get("_id") for e in edge_ids}
        return (path, ctx.relevant_edge_ids.copy())


class StoreExec(ExecNode):
    def __init__(
        self,
        child_exec: ExecNode,
        var_name: str,
        target: NodeSet | EdgeSet | NodeAndEdgeSet,  # TODO add scalar
    ):
        self.child_exec = child_exec
        self.var_name = var_name
        self.target = target

    def execute(self, ctx: ExecContext):
        # TODO: rethink and standardize this approach, e.g use a result class that
        # XXX children must return the new state after their effects

        result = self.child_exec.execute(ctx=ctx)
        node_id_map = ctx.id_map.inv.get
        match self.target:
            case NodeSet():
                if isinstance(result, tuple):
                    nodes, _ = result
                else:
                    nodes = result

                if isinstance(nodes, list):
                    if isinstance(nodes[0], dict):
                        db_ids = [n.get("_id") for n in nodes]
                    else:
                        db_ids = [node_id_map(i) for i in nodes]
                else:
                    db_ids = [node_id_map(i) for i in nodes]
                ctx.intermediate_results[self.var_name] = ("nodes", db_ids)
                return result
            case EdgeSet():
                if isinstance(result, tuple):
                    _, edges = result
                    ctx.intermediate_results[self.var_name] = ("edges", list(edges))
                    return result
                elif isinstance(result, list):
                    edges = result
                    edge_db_ids = [e.get("_id") for e in edges]
                    ctx.intermediate_results[self.var_name] = (
                        "edges",
                        list(edge_db_ids),
                    )
                    return result
            case NodeAndEdgeSet():
                nodes, edges = result
                db_ids = [node_id_map(i) for i in nodes]
                ctx.intermediate_results[self.var_name] = (
                    "nodesandedges",  # TODO distinct via types
                    {
                        "nodes": db_ids,
                        "edges": list(edges),
                    },
                )
                return result
        # XXX intermediate results get overwritten if same var_name is used


class CountExec(ExecNode):
    def __init__(self, target: NodeSet | EdgeSet):
        if isinstance(target, NodeSet):
            self.target = "nodes"
        else:
            self.target = "edges"

    def execute(self, ctx) -> int:
        result = ctx.strategy.count(table=self.target)
        return result


class LabelsExec(ExecNode):
    def __init__(self, target: NodeSet | EdgeSet):
        if isinstance(target, NodeSet):
            self.target = "nodes"
        else:
            self.target = "edges"

    def execute(self, ctx) -> Any:  # XXX check what the result type is
        result = ctx.strategy.labels(table=self.target)
        return result


class ExecBuilder:
    def build(self, algebra_node: AlgebraNode) -> ExecNode:
        if isinstance(algebra_node, ScanNodes):
            return NodeScanExec(
                node_table=algebra_node.table, filter=algebra_node.filter
            )
        if isinstance(algebra_node, ScanEdges):
            return EdgeScanExec(
                edge_table=algebra_node.table, filter=algebra_node.filter
            )

        if isinstance(algebra_node, BuildGraph):
            return BuildGraphExec(
                node_exec=self.build(algebra_node=algebra_node.nodes),
                edge_exec=self.build(algebra_node=algebra_node.edges),
            )
        if isinstance(algebra_node, Selection):
            return SelectionExec(
                predicate=algebra_node.predicate,
                child_exec=self.build(algebra_node=algebra_node.child),
                target=algebra_node.target_type,
            )
        if isinstance(algebra_node, Traverse):
            return TraverseExec(
                child_exec=self.build(algebra_node=algebra_node.child),
                direction=algebra_node.direction,
                filter=algebra_node.filter,
                target=algebra_node.target,
            )
        if isinstance(
            algebra_node,
            (NodeProjection, EdgeProjection, NodeAndEdgeProjection),
        ):
            return ProjectionExec(
                child_exec=self.build(algebra_node=algebra_node.child),
                target=algebra_node.target,
                keys=algebra_node.keys,
                stored_values=algebra_node.stored_values,
            )
        if isinstance(algebra_node, Degree):
            return DegreeExec(
                child_exec=self.build(algebra_node=algebra_node.child),
                direction=algebra_node.direction,
                operation=algebra_node.operation,
                count=algebra_node.count,
            )
        if isinstance(algebra_node, ShortestPath):
            return ShortesPathExec(
                child_exec=self.build(algebra_node=algebra_node.child),
                start=algebra_node.start,
                end=algebra_node.end,
                max_depth=algebra_node.max_depth,
            )
        if isinstance(algebra_node, Store):
            return StoreExec(
                child_exec=self.build(algebra_node=algebra_node.child),
                var_name=algebra_node.var_name,
                target=algebra_node.target,
            )
        if isinstance(algebra_node, Labels):
            return LabelsExec(target=algebra_node.target)
        if isinstance(algebra_node, Count):
            return CountExec(target=algebra_node.target)
