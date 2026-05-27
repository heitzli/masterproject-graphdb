from ...algebra.expression import BinOp, Expr, Key, Literal, UnOp


class BaseBuilder:
    def __init__(self, dialect: str = "postgres"):
        self.dialect = dialect.lower()

    def _value_column(self, value):
        if isinstance(value, bool):
            return "value_boolean"
        if isinstance(value, int):
            return "value_integer"
        if isinstance(value, float):
            return "value_float"
        return "value_string"

    def _literal(self, value):
        if isinstance(value, str):
            return f"'{value.replace("'", "''")}'"
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        return str(value)

    def _compile_logical(self, expr: BinOp, compile_fn):
        return f"({compile_fn(expr.left)} {expr.op} {compile_fn(expr.right)})"

    def _compile_not(self, expr: UnOp, compile_fn):
        if expr.op == "NOT":
            return f"(NOT {compile_fn(expr.expr)})"
        else:
            raise Exception("Only not is supported as unary operation")


class SQLNodeQueryBuilder(BaseBuilder):
    def compile(self, expr: Expr) -> str:
        if isinstance(expr, BinOp):
            if expr.op in {"AND", "OR"}:
                return self._compile_logical(expr, self.compile)
            return self._compile_property(expr)
        if isinstance(expr, UnOp):
            if expr.op == "NOT":
                return self._compile_not(expr, self.compile)
        raise NotImplementedError(type(expr))

    def _compile_property(self, expr: BinOp) -> str:
        if not isinstance(expr.left, Key):
            raise ValueError("Left must be Key")
        prop = expr.left.name
        if not isinstance(expr.right, Literal):
            raise ValueError("Right must be Literal")
        value = expr.right.value

        if prop == "_id":
            if expr.op == "IN":
                if not isinstance(value, list) or not value:
                    return "FALSE"
                in_list = ", ".join(self._literal(v) for v in value)
                return f"n._id IN ({in_list})"
            return f"n._id {expr.op} {self._literal(value)}"
        if prop == "label":
            return f"EXISTS (SELECT 1 FROM node_labels l WHERE l.node_id=n._id AND l.label={self._literal(value)})"
        if expr.op == "IN":
            if not isinstance(value, list) or not value:
                return "FALSE"
            col = self._value_column(value[0])
            in_list = ", ".join(self._literal(v) for v in value)
            return f"EXISTS (SELECT 1 FROM node_properties p WHERE p.node_id=n._id AND p.key='{prop}' AND p.{col} IN ({in_list}))"
        sql_op = "=" if expr.op == "CONTAINS" else expr.op
        col = self._value_column(value)
        return f"EXISTS (SELECT 1 FROM node_properties p WHERE p.node_id=n._id AND p.key='{prop}' AND p.{col} {sql_op} {self._literal(value)})"


class SQLEdgeQueryBuilder(BaseBuilder):
    def compile(self, expr: Expr) -> str:
        if isinstance(expr, BinOp):
            if expr.op in {"AND", "OR"}:
                return self._compile_logical(expr, self.compile)
            return self._compile_property(expr)
        if isinstance(expr, UnOp):
            if expr.op == "NOT":
                return self._compile_not(expr, self.compile)
        raise NotImplementedError(type(expr))

    def _compile_property(self, expr: BinOp) -> str:
        if not isinstance(expr.left, Key):
            raise ValueError("Left must be Key")
        prop = expr.left.name
        if not isinstance(expr.right, Literal):
            raise ValueError("Right must be Literal")
        value = expr.right.value

        if prop == "_id":
            if expr.op == "IN":
                if not isinstance(value, list) or not value:
                    return "FALSE"
                in_list = ", ".join(self._literal(v) for v in value)
                return f"e._id IN ({in_list})"
            return f"e._id {expr.op} {self._literal(value)}"
        if prop in {"_src", "_dest", "label"}:
            return f"e.{prop} {expr.op} {self._literal(value)}"
        if expr.op == "IN":
            if not isinstance(value, list) or not value:
                return "FALSE"
            col = self._value_column(value[0])
            in_list = ", ".join(self._literal(v) for v in value)
            return f"EXISTS (SELECT 1 FROM edge_properties ep WHERE ep.edge_id=e._id AND ep.key='{prop}' AND ep.{col} IN ({in_list}))"
        sql_op = "=" if expr.op == "CONTAINS" else expr.op
        col = self._value_column(value)
        return f"EXISTS (SELECT 1 FROM edge_properties ep WHERE ep.edge_id=e._id AND ep.key='{prop}' AND ep.{col} {sql_op} {self._literal(value)})"


def build_node_query(
    expr: Expr,
    projection: list[str] | None = None,
    dialect: str = "postgres",
) -> str:
    compiler = SQLNodeQueryBuilder(dialect)
    where_sql = compiler.compile(expr)

    if not projection:
        query = f"""
            SELECT n._id,
                l.label,
                p.key,
                p.value_type,
                p.value_string,
                p.value_integer,
                p.value_float,
                p.value_boolean
            FROM nodes n
            LEFT JOIN node_labels l ON l.node_id = n._id
            LEFT JOIN node_properties p ON p.node_id = n._id
            WHERE {where_sql}
            ORDER BY n._id
        """
        # print(query)
        return query

    if projection:
        property_keys = [p for p in projection if p not in {"_id", "label"}]
        include_label = "label" in projection

        select_parts = ["n._id"]
        if include_label:
            select_parts.append("l.label")
        if property_keys:
            select_parts.extend(
                [
                    "p.key",
                    "p.value_type",
                    "p.value_string",
                    "p.value_integer",
                    "p.value_float",
                    "p.value_boolean",
                ]
            )

        label_join = (
            "LEFT JOIN node_labels l ON l.node_id = n._id" if include_label else ""
        )

        if property_keys:
            prop_filter = (
                " AND ("
                + " OR ".join(f"p.key = '{key}'" for key in property_keys)
                + " OR p.key IS NULL)"
            )
            properties_join = (
                f"LEFT JOIN node_properties p ON p.node_id = n._id{prop_filter}"
            )
        else:
            properties_join = ""

        query = f"""
            SELECT {", ".join(select_parts)}
            FROM nodes n
            {label_join}
            {properties_join}
            WHERE {where_sql}
            ORDER BY n._id;
        """
        # print(query)
        return query


def build_edge_query(
    expr: Expr, projection: list[str] | None = None, dialect: str = "postgres"
) -> str:
    compiler = SQLEdgeQueryBuilder(dialect)
    where_sql = compiler.compile(expr)

    if not projection:
        query = f"""
            SELECT e._id,
                e._src,
                e._dest,
                e.label,
                ep.key,
                ep.value_type,
                ep.value_string,
                ep.value_integer,
                ep.value_float,
                ep.value_boolean
            FROM edges e
            LEFT JOIN edge_properties ep ON ep.edge_id = e._id
            WHERE {where_sql}
            ORDER BY e._id;
        """
        # print(query)
        return query

    if projection:
        property_keys = [
            p for p in projection if p not in {"_id", "_src", "_dest", "label"}
        ]
        include_label = "label" in projection

        select_parts = ["e._id", "e._src", "e._dest"]
        if include_label:
            select_parts.append("e.label")
        if property_keys:
            select_parts.extend(
                [
                    "ep.key",
                    "ep.value_type",
                    "ep.value_string",
                    "ep.value_integer",
                    "ep.value_float",
                    "ep.value_boolean",
                ]
            )

        if property_keys:
            prop_filter = (
                " AND ("
                + " OR ".join(f"ep.key = '{key}'" for key in property_keys)
                + " OR ep.key IS NULL)"
            )
            properties_join = (
                f"LEFT JOIN edge_properties ep ON ep.edge_id = e._id{prop_filter}"
            )
        else:
            properties_join = ""

        query = f"""
            SELECT {", ".join(select_parts)}
            FROM edges e
            {properties_join}
            WHERE {where_sql}
            ORDER BY e._id;
        """
        # print(query)
        return query
