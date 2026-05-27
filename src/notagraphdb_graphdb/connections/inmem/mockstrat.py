from typing import Any

from ...algebra.expression import BinOp, Expr, Key, Literal
from ..abstract import DBStrategy


# TODO implement NOT ~ operator
class MockStrategy(DBStrategy):
    def __init__(self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]):
        self.db = {"nodes": nodes, "edges": edges}

    def _eval_expr(self, expr: Any, record: dict) -> Any:
        if isinstance(expr, Key):
            return record.get(expr.name)

        if isinstance(expr, Literal):
            return expr.value

        if isinstance(expr, BinOp):
            left = self._eval_expr(expr.left, record)
            right = self._eval_expr(expr.right, record)

            op_map = {
                "=": lambda left, right: left == right,
                "!=": lambda left, right: left != right,
                ">": lambda left, right: left > right,
                ">=": lambda left, right: left >= right,
                "<": lambda left, right: left < right,
                "<=": lambda left, right: left <= right,
                "AND": lambda left, right: left and right,
                "OR": lambda left, right: left or right,
                "IN": lambda left, right: left in right,
            }

            op_func = op_map.get(expr.op)
            if op_func:
                return op_func(left, right)
            raise ValueError(f"Unsupported operator: {expr.op}")

        return expr

    def table_scan(
        self,
        table: str,
        projection: list[str] | None = None,
        return_iterator: bool = False,
    ):
        res = self.db.get(table)

        if return_iterator:
            if projection:
                return ({c: r[c] for c in projection if c in r} for r in res)
            return iter(res)
        else:
            if projection:
                res = [{c: r[c] for c in projection if c in r} for r in res]
            return res

    def filter_scan(
        self,
        table: str,
        projection: list[str] | None = None,
        filter: dict | None = None,
        return_iterator: bool = False,
    ):
        projection = projection if projection is not None else []
        res = self.db.get(table)

        if filter is not None:
            if isinstance(filter, Expr):
                if (
                    filter.op == "IN"
                ):  # FIXME, quick hack to be able to get final result
                    # pass
                    res = [d for d in res if d[filter.left.name] in filter.right.value]
                else:
                    res = [d for d in res if self._eval_expr(filter, d)]
            else:
                # FIXME: what if multiple? need to AND / OR results
                for key, val in filter.items():
                    # FIXME just for demo using in
                    res = [d for d in res if d.get(key) in val]
        if return_iterator:
            if projection:
                return ({c: r[c] for c in projection if c in r} for r in res)
            return iter(res)
        else:
            if projection:
                res = [{c: r[c] for c in projection if c in r} for r in res]
            return res

    def close_connection(self):
        pass
