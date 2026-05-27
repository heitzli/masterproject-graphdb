from typing import Any, Literal

def map_edges(
    edges: list[dict[str, Any]], id_map: dict[int, int]
) -> tuple[list[int], list[int], dict[int, tuple[int, int]], list[int]]:
    """
    Map edges to graph coordinates.

    Args:
        edges: List of edge dictionaries with _src, _dest, and _id keys
        id_map: Mapping from node IDs to indices

    Returns:
        Tuple of (rows, columns, edge_id_to_coords, relevant_edge_ids)
    """
    ...

def build_mode() -> Literal["release"] | Literal["debug"]:
    """
    Helper function to check whether the library is built in release or debug mode
    """
    ...
