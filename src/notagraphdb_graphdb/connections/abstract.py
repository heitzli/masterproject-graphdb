from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class DBConnection:
    def __init__(self, strategy: DBStrategy):
        self._strategy: DBStrategy = strategy

    @property
    def strategy(self) -> DBStrategy:
        return self._strategy

    @strategy.setter
    def strategy(self, strategy: DBStrategy) -> None:
        self._strategy = strategy

    def execute_table_scan(
        self,
        table: str,
        projection: list[str] | None = None,
        return_iterator: bool = False,
    ) -> Any:  # TODO proper type: List[ID]? DB_ID = int | str | whatever
        return self._strategy.table_scan(
            table=table, projection=projection, return_iterator=return_iterator
        )

    def execute_filter_scan(
        self,
        table: str,
        filter: dict | None = None,
        projection: list[str] | None = None,
        return_iterator: bool = False,
    ) -> Any:  # TODO proper ret type, filter on kv
        return self._strategy.filter_scan(
            table=table,
            filter=filter,
            projection=projection,
            return_iterator=return_iterator,
        )


class DBStrategy(ABC):
    @abstractmethod
    def table_scan(
        self, table: str, projection: list[str], return_iterator: bool = False
    ):
        pass

    @abstractmethod
    def filter_scan(
        self,
        table: str,
        projection: list[str],
        filter: dict,
        return_iterator: bool = False,
    ):
        pass

    # XXX count and labels are quick hacks for the eval, TODO think about proper integration of that functionality!

    @abstractmethod
    def count(table: str) -> int:
        pass

    @abstractmethod
    def labels(table: str) -> set[str]:
        pass

    @abstractmethod
    def close_connection(self):
        pass
