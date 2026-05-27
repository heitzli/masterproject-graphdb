from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Literal

from .expression import Expr
from .types import (
    AlgebraType,
    Direction,
    EdgeSet,
    MatrixType,
    NodeAndEdgeSet,
    NodeSet,
    ScalarType,
)


class AlgebraNode(ABC):
    blocking: bool = True  # maybe at some point we can stream operations:)
    output_type: AlgebraType

    @abstractmethod
    def children(self) -> list[AlgebraNode]:
        pass

    def print_tree(self, indent=0):
        print("  " * indent + repr(self))
        for child in self.children():
            child.print_tree(indent + 1)


class ScanNodes(AlgebraNode):
    output_type = NodeSet()

    def __init__(self, table: str = "nodes", filter: Expr | None = None):
        self.table = table
        self.filter = filter

    def children(self) -> list[AlgebraNode]:
        return []

    def __repr__(self):
        return f"ScanNodes({self.table})"


class ScanEdges(AlgebraNode):
    output_type = EdgeSet()

    def __init__(self, table: str = "edges", filter: Expr | None = None):
        self.table = table
        self.filter = filter

    def children(self) -> list[AlgebraNode]:
        return []

    def __repr__(self):
        return f"ScanEdges({self.table})"


class BuildGraph(AlgebraNode):
    output_type = MatrixType()

    def __init__(self, nodes: ScanNodes, edges: ScanEdges):
        assert isinstance(nodes.output_type, NodeSet)
        assert isinstance(edges.output_type, EdgeSet)
        self.nodes = nodes
        self.edges = edges

    def children(self):
        return [self.nodes, self.edges]

    def __repr__(self):
        return "BuildGraph"


class Traverse(AlgebraNode):
    output_type = MatrixType()

    def __init__(
        self,
        child: AlgebraNode,
        direction: Literal["successor", "predecessor"],
        filter: Expr | None,
        target: NodeSet | EdgeSet | None,
    ):
        self.child = child
        assert direction == "successor" or direction == "predecessor"
        self.direction = direction
        self.filter = filter
        self.target = target
        if isinstance(self.target, NodeSet):
            raise NotImplementedError(
                "Per hop node filtering not implemented yet. Use .filter(..., target=NodeSet())"
            )
        if self.filter is not None and not self.target:
            raise Exception

    def children(self) -> list[AlgebraNode]:
        return [self.child]

    def __repr__(self):
        return f"Traverse({self.direction})"


class Selection(AlgebraNode):
    def __init__(
        self,
        predicate: Expr,
        child: AlgebraNode,
        # value_vector: AlgebraNode | None = None,
        target_type: AlgebraType | None = None,
    ):
        self.predicate = predicate
        self.child = child
        # self.value_vector = value_vector  # TODO unused

        child_type = child.output_type
        # TODO check if this is still needed!
        # if isinstance(child_type, tuple):
        #   if target_type is None:
        #        raise TypeError(
        #            "Child produces multiple output types. Selection requires explicit target_type."
        #        )
        #    if not any(isinstance(t, target_type.__class__) for t in child_type):
        #        raise TypeError(
        #            f"target_type={target_type} not in child output types {child_type}"
        #        )

        if not isinstance(child_type, (NodeSet, EdgeSet, MatrixType, NodeAndEdgeSet)):
            raise TypeError(
                f"Selection only allowed on NodeSet or EdgeSet, got {child_type}"
            )
        if isinstance(child_type, MatrixType):
            if not isinstance(target_type, (NodeSet, EdgeSet)):
                raise TypeError(
                    "Matrix Selection target_type must be NodeSet or EdgeSet"
                )

        self.target_type = target_type
        self.output_type = child_type

    def children(self) -> list[AlgebraNode]:
        return [self.child]

    def __repr__(self):
        pred_str = self.predicate.pretty()
        type_str = f", target_type={self.target_type}" if self.target_type else ""
        return f"Selection({pred_str}{type_str})"


# TODO: ADD a scalar projection? or use below aggregation e.g max node degree etc?
class EdgeProjection(AlgebraNode):
    output_type = EdgeSet()

    def __init__(self, child: AlgebraNode, keys: list[str], stored_values: list[str]):
        assert isinstance(
            child.output_type, (MatrixType, NodeSet, NodeAndEdgeSet, EdgeSet)
        )
        self.child = child
        self.keys = keys
        self.stored_values = stored_values
        self.target = self.output_type

    def children(self):
        return [self.child]

    def __repr__(self):
        return "EdgeProjection"


class NodeProjection(AlgebraNode):
    output_type = NodeSet()

    def __init__(self, child: AlgebraNode, keys: list[str], stored_values: list[str]):
        assert isinstance(child.output_type, (MatrixType, NodeSet, NodeAndEdgeSet))
        self.child = child
        self.keys = keys
        self.stored_values = stored_values
        self.target = self.output_type

    def children(self):
        return [self.child]

    def __repr__(self):
        return f"NodeProjection(keys={self.keys})"


class NodeAndEdgeProjection(AlgebraNode):
    output_type = NodeAndEdgeSet(node_set=NodeSet(), edge_set=EdgeSet())

    def __init__(
        self,
        child: AlgebraNode,
        keys: tuple[list[str], list[str]] = ([], []),
        stored_values: list[str] = [],
    ):
        assert isinstance(child.output_type, (MatrixType, NodeAndEdgeSet))
        self.child = child
        self.keys = keys
        self.stored_values = stored_values
        self.target = self.output_type

    def children(self):
        return [self.child]

    def __repr__(self):
        return "NodeEdgeProjection"


class Degree(AlgebraNode):
    def __init__(
        self, child: AlgebraNode, direction: Direction, operation: str, count: int
    ):
        assert isinstance(child.output_type, MatrixType)
        self.child = child
        self.direction = direction
        self.operation = operation
        self.count = count
        self.output_type = child.output_type

    def children(self):
        return [self.child]

    def __repr__(self):
        return f"Degree(direction={self.direction}, {self.operation}{self.count})"


class ShortestPath(AlgebraNode):
    # TODO: what is the output_type of shortest path?
    output_type = MatrixType()

    def __init__(
        self, child: AlgebraNode, start: Expr, end: Expr, max_depth: int | None
    ):
        assert isinstance(child.output_type, MatrixType)
        self.child = child
        self.start = start
        self.end = end
        self.max_depth = max_depth

    def children(self):
        return [self.child]

    def __repr__(self):
        return f"ShortestPath(start={self.start.pretty()}, end={self.end.pretty()}, max_depth={self.max_depth})"


class Store(AlgebraNode):
    def __init__(
        self,
        child: AlgebraNode,
        var_name: str,
        target: NodeSet | EdgeSet | NodeAndEdgeSet,
    ):
        self.child = child
        self.var_name = var_name
        self.target = target
        self.output_type = child.output_type

    def children(self):
        return [self.child]

    def __repr__(self):
        return f"StoreIntermediateResult({self.var_name}, target={self.target})"


# TODO currently only use as direct function call for eval
class Labels(AlgebraNode):
    def __init__(self, target: NodeSet | EdgeSet):
        self.target = target

    def children(self):
        return []

    def __repr__(self):
        return "Labels"


# TODO currently only use as direct function call for eval
class Count(AlgebraNode):
    def __init__(self, target: NodeSet | EdgeSet):
        self.target = target

    def children(self):
        return []

    def __repr__(self):
        return "Count"


# region unused


# XXX currently unused
class KeyProjection(AlgebraNode):
    def __init__(self, keys: list[str], child: AlgebraNode):
        assert isinstance(child.output_type, NodeAndEdgeSet)
        self.keys = keys
        self.child = child
        self.output_type = child.output_type

    def children(self) -> list[AlgebraNode]:
        return [self.child]

    def __repr__(self):
        return f"KeyProjection({self.keys})"


# XXX currently unused


class AggregationFunction(StrEnum):
    COUNT = "COUNT"
    SUM = "SUM"
    MIN = "MIN"
    MAX = "MAX"
    AVG = "AVG"


# XXX currently unused
# XXX for the moment ignore aggregation with grouping such that it is always a scalar result
class Aggregate(AlgebraNode):
    output_type = ScalarType()

    def __init__(
        self, func: AggregationFunction, child: AlgebraNode
    ):  # , by: list[str] | None = None):
        self.func = func
        # self.by = by
        self.child = child

    def children(self):
        return [self.child]

    def __repr__(self):
        return f"Aggregate({self.func})"  # , by={self.by})"


# XXX currently unused
class Distinct(AlgebraNode):
    def __init__(
        self,
        child: AlgebraNode,
        target_type: AlgebraType | None = None,
        property: str | None = None,
    ):
        self.child = child
        self.property = property

        child_type = child.output_type
        if isinstance(child_type, tuple):
            if target_type is None:
                raise TypeError(
                    "Child produces multiple output types. Distinct requires explicit target_type."
                )
            if not any(isinstance(t, target_type.__class__) for t in child_type):
                raise TypeError(
                    f"target_type={target_type} not in child output types {child_type}"
                )
            self.target_type = target_type
        else:
            if not isinstance(
                child_type, (NodeSet, EdgeSet)
            ):  # TODO check if this works
                raise TypeError(
                    f"Distinct only allowed on NodeSet or EdgeSet, got {child_type}"
                )
            self.target_type = None

        self.output_type = child_type if self.target_type is None else target_type

    def children(self) -> list[AlgebraNode]:
        return [self.child]

    def __repr__(self):
        prop_str = f", property={self.property}" if self.property else ""
        target_str = (
            f"target_type={self.target_type}"
            if self.target_type
            else f"{self.child.output_type}"
        )
        return f"Distinct({target_str}{prop_str})"


# endregion
