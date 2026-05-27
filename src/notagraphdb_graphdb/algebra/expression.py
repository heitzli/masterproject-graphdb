from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class Expr:
    @staticmethod
    def _to_expr(v):
        return v if isinstance(v, Expr) else Literal(v)

    def __gt__(self, other: Expr) -> BinOp:
        return BinOp(op=">", left=self, right=self._to_expr(other))

    def __ge__(self, other: Expr) -> BinOp:
        return BinOp(op=">=", left=self, right=self._to_expr(other))

    def __lt__(self, other: Expr) -> BinOp:
        return BinOp(op="<", left=self, right=self._to_expr(other))

    def __le__(self, other: Expr) -> BinOp:
        return BinOp(op="<=", left=self, right=self._to_expr(other))

    def __eq__(self, other: Expr) -> BinOp:
        return BinOp(op="=", left=self, right=self._to_expr(other))

    def __ne__(self, other: Expr) -> BinOp:
        return BinOp(op="!=", left=self, right=self._to_expr(other))

    def __and__(self, other: Expr) -> BinOp:
        return BinOp(op="AND", left=self, right=self._to_expr(other))

    def __or__(self, other: Expr) -> BinOp:
        return BinOp(op="OR", left=self, right=self._to_expr(other))

    def __rshift__(self, other: Expr) -> BinOp:
        return BinOp(op="IN", left=self, right=self._to_expr(other))

    def __lshift__(self, other: Expr) -> BinOp:
        return BinOp(op="CONTAINS", left=self, right=self._to_expr(other))

    def __invert__(self) -> Expr:
        return UnOp(op="NOT", expr=self)

    def __bool__(self):
        raise TypeError("Query expressions cannot be evaluated as booleans.")

    def pretty(self) -> str:
        if isinstance(self, Key):
            return self.name
        if isinstance(self, Literal):
            if isinstance(self.value, list):
                return f"[ {len(self.value)} ]"
            return repr(self.value)
        if isinstance(self, BinOp):
            return f"({self.left.pretty()} {self.op} {self.right.pretty()})"
        return str(self)

    # TODO maybe add a way to skip materialization pass if none of the child nodes are delayed
    def materialize(self, ctx_intermediate_results: dict[str, Any]) -> Expr:
        if isinstance(self, DynamicLiteral):
            if self.value not in ctx_intermediate_results:
                raise KeyError(f"No intermediate result with key {self.value} found")
            return Literal(value=ctx_intermediate_results[self.value][1])

        if isinstance(self, BinOp):
            return BinOp(
                op=self.op,
                left=self.left.materialize(
                    ctx_intermediate_results=ctx_intermediate_results
                ),
                right=self.right.materialize(
                    ctx_intermediate_results=ctx_intermediate_results
                ),
            )
        return self


@dataclass(frozen=True, eq=False)
class Key(Expr):
    name: str

    def __hash__(self):
        return hash(("Key", self.name))


@dataclass(frozen=True, eq=False)
class Literal(Expr):
    value: Any

    def __hash__(self):
        try:
            return hash(("Literal", self.value))
        except TypeError:
            if isinstance(self.value, list):
                return hash(("Literal", tuple(self.value)))
            return hash(("Literal", str(self.value)))


@dataclass(frozen=True, eq=False)
class DynamicLiteral(
    Expr
):  # TODO check if want to hash over materialized set -> since same value could be in different variables
    value: str  # maps to key in ctx intermediate value dict

    def __hash__(self):
        return hash(("DynamicLiteral", self.value))


@dataclass(frozen=True, eq=False)
class BinOp(Expr):
    op: str
    left: Expr
    right: Expr

    def __hash__(self):
        return hash(("BinOp", self.op, hash(self.left), hash(self.right)))


@dataclass(frozen=True, eq=False)
class UnOp(Expr):
    op: str
    expr: Expr

    def __hash__(self):
        return hash(("UnOp", self.op, hash(self.expr)))


def key(name: str) -> Key:
    return Key(name)


def lit(value: Any) -> Literal:
    return Literal(value)


def dynamic(value: str) -> DynamicLiteral:
    return DynamicLiteral(value=value)
