from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
from psycopg.rows import dict_row

from ...algebra.expression import Expr
from ..abstract import DBStrategy
from .query_builder import build_edge_query, build_node_query

if TYPE_CHECKING:
    from psycopg import Connection, Cursor


class PostgresStrategy(DBStrategy):
    def __init__(self, host: str, port: int, dbname: str):
        self.host = host
        self.port = port
        self.dbname = dbname
        self._connection: Connection = psycopg.connect(
            f"host={host} port={port} user=postgres dbname={dbname}"
        )

    def _build_psql_query(
        self, expr: Expr, table: str, projection: list[str] | None = None
    ) -> str:
        if table == "nodes":
            return build_node_query(
                expr=expr, projection=projection, dialect="postgres"
            )
        elif table == "edges":
            return build_edge_query(
                expr=expr, projection=projection, dialect="postgres"
            )
        raise Exception(f"Unknown table: {table}")

    def table_scan(self, table: str, projection: list[str], return_iterator=False):
        if projection:
            t = ["t." + p for p in projection]
            sql_projection = ", ".join(t)
        else:
            if table == "nodes":
                sql_projection = "t._id"
            elif table == "edges":
                sql_projection = "t._id, t._src, t._dest"
            sql_projection = "*"
        query = f"Select {sql_projection} from {table} t;"

        if return_iterator:

            def _cursor_generator():
                with self._connection.cursor(row_factory=dict_row) as cur:
                    cur.execute(query=query)
                    yield from cur

            return _cursor_generator()

        else:
            with self._connection.cursor(row_factory=dict_row) as cur:
                cur.execute(query=query)
                return cur.fetchall()

    def filter_scan(self, table, projection, filter, return_iterator=False):
        query = self._build_psql_query(expr=filter, table=table, projection=projection)

        if return_iterator:

            def _cursor_generator():
                with self._connection.cursor(row_factory=dict_row) as cur:
                    cur.execute(query=query)
                    yield from self._group_rows(cursor=cur, table=table)

            return _cursor_generator()
        else:
            with self._connection.cursor(row_factory=dict_row) as cur:
                cur.execute(query=query)
                return list(self._group_rows(cursor=cur, table=table))

    def close_connection(self):
        return self._connection.close()

    # TODO think about how this can be pushed down in a more general way than implementing it here
    def count(self, table: str):
        query = f"Select Count(*) from {table}"
        with self._connection.cursor(row_factory=dict_row) as cur:
            res: Cursor = cur.execute(query=query)
            return res.fetchone()
        pass

    def labels(self, table: str):
        if table == "nodes":
            query = "Select Distinct label from node_labels;"
        if table == "edges":
            query = "Select Distinct label from edges;"
        with self._connection.cursor(row_factory=dict_row) as cur:
            res: Cursor = cur.execute(query=query)
            return res.fetchall()

        pass

    # XXX this approach only works if there are ids in the results, for aggregates etc this wont work
    @staticmethod
    def _group_rows(cursor, table):
        current_id = None
        current_obj = None
        labels = set()
        properties = {}

        for row in cursor:
            obj_id = row["_id"]
            if current_id is not None and obj_id != current_id:
                if labels:
                    current_obj["label"] = list(labels)
                if properties:
                    current_obj.update(properties)
                yield current_obj

                labels = set()
                properties = {}

            if obj_id != current_id:
                current_id = obj_id
                current_obj = {"_id": obj_id}
                if table == "edges":
                    current_obj["_src"] = row.get("_src")
                    current_obj["_dest"] = row.get("_dest")

            if "label" in row and row["label"] is not None:
                labels.add(row["label"])

            if "key" in row and row["key"] is not None:
                key = row["key"]
                value_type = row["value_type"]

                if value_type.startswith("list["):
                    base_type = value_type[5:-1]
                else:
                    base_type = value_type
                if base_type == "string":
                    value = row["value_string"]
                elif base_type == "integer":
                    value = row["value_integer"]
                elif base_type == "float":
                    value = row["value_float"]
                elif base_type == "boolean":
                    value = row["value_boolean"]

                if value_type.startswith("list["):
                    if key not in properties:
                        properties[key] = []
                    if value not in properties[key]:
                        properties[key].append(value)
                else:
                    properties[key] = value

        if current_obj is not None:
            if labels:
                current_obj["label"] = list(labels)
            if properties:
                current_obj.update(properties)
            yield current_obj
