from abc import ABC
from enum import StrEnum


class AlgebraType(ABC):
    pass


class NodeSet(AlgebraType):
    def __repr__(self):
        return "NodeSet"


class EdgeSet(AlgebraType):
    def __repr__(self):
        return "EdgeSet"


class NodeAndEdgeSet(AlgebraType):
    def __init__(self, node_set: NodeSet = NodeSet(), edge_set: EdgeSet = EdgeSet()):
        self.node_set = node_set
        self.edge_set = edge_set

    def __repr__(self):
        return "NodeAndEdgeSet"


class MatrixType(AlgebraType):
    def __repr__(self):
        return "MatrixType"


class ScalarType(AlgebraType):
    # XXX typed scalars?
    def __repr__(self):
        return "ScalarType"


class VectorType(AlgebraType):
    def __repr__(self):
        return "VectorType"


class Direction(StrEnum):
    IN = "IN"
    OUT = "OUT"
    BOTH = "BOTH"
