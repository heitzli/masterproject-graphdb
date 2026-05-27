from __future__ import annotations

from pymongo import MongoClient

from ...algebra.expression import BinOp, Expr, Key, Literal, UnOp
from ..abstract import DBStrategy


class MongoDBStrategy(DBStrategy):
    def __init__(self, host: str, port: int):
        self._client = MongoClient(host=host, port=port)
        self._database = self._client.get_database("gdb")

    def _build_mongo_filter(self, expr: Expr) -> dict:
        if isinstance(expr, Key):
            return expr.name

        if isinstance(expr, Literal):
            return expr.value

        if isinstance(expr, BinOp):
            left = self._build_mongo_filter(expr=expr.left)
            right = self._build_mongo_filter(expr=expr.right)

            # XXX can match arrays here aswell, maybe in future also support $all with dedicated operator?
            if expr.op == "=":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: expr.right.value}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: expr.left.value}
                else:
                    raise ValueError("Equality requires Key = Literal or Literal = Key")

            if expr.op == "!=":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$ne": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$ne": expr.left.value}}

            if expr.op == "IN":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$in": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$in": expr.left.value}}

            if expr.op == "AND":
                return {"$and": [left, right]}

            if expr.op == "OR":
                return {"$or": [left, right]}

            if expr.op == "<=":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$lte": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$lte": expr.left.value}}

            if expr.op == "<":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$lt": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$lt": expr.left.value}}

            if expr.op == ">=":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$gte": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$gte": expr.left.value}}

            if expr.op == ">":
                if isinstance(expr.left, Key) and isinstance(expr.right, Literal):
                    return {expr.left.name: {"$gt": expr.right.value}}
                elif isinstance(expr.right, Key) and isinstance(expr.left, Literal):
                    return {expr.right.name: {"$gt": expr.left.value}}
            else:
                raise ValueError(f"Unsupported operator: {expr.op}")

        if isinstance(expr, UnOp):
            child_expr = self._build_mongo_filter(expr=expr.expr)

            if expr.op == "NOT":
                return {"$nor": [child_expr]}
        raise ValueError(f"Unsupported expression type: {type(expr)}")

    # for the moment get all values, maybe add projection arg or dedicated id only
    def table_scan(
        self,
        table: dict | None = None,
        projection: list[str] | None = None,
        return_iterator: bool = False,
    ) -> list:
        projection = projection if projection else []
        db = self._database
        coll = db.get_collection(name=table)

        if return_iterator:

            def _cursor_generator():
                with coll.find(projection={c: 1 for c in projection}) as cur:
                    yield from cur

            return _cursor_generator()
        else:
            res = coll.find(projection={c: 1 for c in projection})
            return res.to_list()

    def filter_scan(
        self,
        table,
        filter: dict | None = None,
        projection: list[str] | None = None,
        return_iterator: bool = False,
    ) -> list:
        projection = projection if projection else []
        db = self._database
        if isinstance(filter, Expr):
            mongo_filter = self._build_mongo_filter(expr=filter)
        else:
            mongo_filter = filter if filter else {}

        coll = db.get_collection(name=table)

        if return_iterator:

            def _cursor_generator():
                with coll.find(
                    filter=mongo_filter, projection={c: 1 for c in projection}
                ) as cur:
                    yield from cur

            return _cursor_generator()
        else:
            res = coll.find(filter=mongo_filter, projection={c: 1 for c in projection})
            return res.to_list()

    def count(self, table):
        coll = self._database.get_collection(name=table)
        res = coll.count_documents(filter={})
        return res

    def labels(self, table):
        coll = self._database.get_collection(name=table)
        res = coll.distinct("label")
        return res

    def close_connection(self) -> None:
        self._client.close()
