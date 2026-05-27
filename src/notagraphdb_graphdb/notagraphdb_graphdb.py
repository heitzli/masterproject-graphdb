from typing import ClassVar, Iterator, Type

from pydantic.dataclasses import dataclass

from notagraphdb_graphdb import (
    DBStrategy,
    MockStrategy,
    MongoDBStrategy,
    PostgresStrategy,
)
from notagraphdb_graphdb.algebra.execution import ExecBuilder, ExecContext
from notagraphdb_graphdb.algebra.expression import Expr
from notagraphdb_graphdb.algebra.query import Query


@dataclass
class DBConfig:
    name: str
    host: str
    port: int
    alias: str | None = None
    extra_params: dict | None = None


# TODO add add_connection_from conf file maybe
class NotAGraphDBGraphDB:
    # Registry Pattern
    _STRATEGIES: ClassVar[dict[str, Type[DBStrategy]]] = {
        "mongodb": MongoDBStrategy,
        "inmem": MockStrategy,
        "postgres": PostgresStrategy,
    }

    def __init__(self, connection: DBStrategy):
        # Keep this for the future
        self._connections: dict[str, DBStrategy] = {}
        self.connection = connection
        self.ctx = ExecContext(strategy=self.connection)

    @classmethod
    def register_strategy(cls, name: str, strategy_class: Type[DBStrategy]) -> None:
        if not issubclass(strategy_class, DBStrategy):
            raise TypeError("Strategy Class must inherit from DBStrategy")
        cls._STRATEGIES[name] = strategy_class

    @classmethod
    def unregister_strategy(cls, name: str) -> None:
        cls._STRATEGIES.pop(name, None)

    @classmethod
    def list_available_strategies(cls) -> list[str]:
        return list(cls._STRATEGIES.keys())

    def add_connection(
        self,
        db_config: DBConfig,
    ) -> str:
        connection_id = (
            db_config.alias or f"{db_config.name}_{db_config.host}_{db_config.host}"
        )
        strategy_class = self._STRATEGIES.get(db_config.name)
        if not strategy_class:
            raise ValueError(
                f"Unsupported database: {db_config.name}. "
                f"Supported databases: {', '.join(self._STRATEGIES.keys())}"
            )
        # TODO replace with dataclass and allow etra fields
        kwargs = {"host": db_config.host, "port": db_config.port}
        if db_config.extra_params:
            kwargs.update(db_config.extra_params)

        self._connections[connection_id] = strategy_class(**kwargs)

        return connection_id

    def get_connection(self, connection_id: str) -> DBStrategy:
        if connection := self._connections.get(connection_id, None):
            return connection
        else:
            raise KeyError(
                f"Connection '{connection_id}' not found. "
                f"Available connections: {', '.join(self._connections.keys())}"
            )

    def execute(self, query: Query) -> dict[str, Iterator]:
        query_plan = query.build()
        exec_plan = ExecBuilder().build(algebra_node=query_plan)
        res = exec_plan.execute(ctx=self.ctx)
        return res

    def close(self):
        self.connection.close_connection()
