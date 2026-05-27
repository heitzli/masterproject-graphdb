import json
import shutil
from pathlib import Path
from typing import Any, Optional

import networkx as nx
import pydot
from pydantic.dataclasses import dataclass


@dataclass
class Node:
    _id: int
    label: str | list[str]
    name: str
    # Optional fields that may not be present in projections
    age: Optional[int] = None
    gender: Optional[str] = None
    city: Optional[str] = None
    interests: Optional[list[str]] = None
    # Store any additional fields from projection
    extra: dict[str, Any] = None

    def __post_init__(self):
        if self.extra is None:
            self.extra = {}


@dataclass
class Edge:
    _id: int
    _src: int
    _dest: int
    label: str
    # Store any additional fields
    extra: dict[str, Any] = None

    def __post_init__(self):
        if self.extra is None:
            self.extra = {}


@dataclass
class NodePropertyGraph:
    nodes: list[Node]
    edges: list[Edge]


def load_graph_from_query_result(data: dict) -> NodePropertyGraph:
    nodes = []
    for node_data in data.get("nodes", []):
        required = {
            "_id": node_data.get("_id"),
            "label": node_data.get("label"),
            "name": node_data.get("name"),
        }
        optional = {
            "age": node_data.get("age"),
            "gender": node_data.get("gender"),
            "city": node_data.get("city"),
            "interests": node_data.get("interests"),
        }
        extra = {
            k: v
            for k, v in node_data.items()
            if k not in ["_id", "label", "name", "age", "gender", "city", "interests"]
        }

        nodes.append(Node(**required, **optional, extra=extra))

    edges = []
    for edge_data in data.get("edges", []):
        required = {
            "_id": edge_data.get("_id"),
            "_src": edge_data.get("_src"),
            "_dest": edge_data.get("_dest"),
            "label": edge_data.get("label"),
        }
        extra = {
            k: v
            for k, v in edge_data.items()
            if k not in ["_id", "_src", "_dest", "label"]
        }

        edges.append(Edge(**required, extra=extra))

    return NodePropertyGraph(nodes=nodes, edges=edges)


def load_graph_from_json(file_path: str) -> NodePropertyGraph:
    with open(file_path, "r") as f:
        data = json.load(f)
    nodes = [Node(**node) for node in data.get("nodes")]
    edges = [Edge(**edge) for edge in data.get("edges")]
    return NodePropertyGraph(nodes=nodes, edges=edges)


def draw_png(data) -> None:
    # path_to_data = Path(__file__).parent.parent / "data"
    # hand crafted synth data with ~9% edges
    npg = load_graph_from_query_result(data=data)
    G = nx.MultiDiGraph()

    for node in npg.nodes:
        node_attrs = {
            "label": node.name,
            "node_label": node.label,
        }
        if node.age is not None:
            node_attrs["age"] = str(node.age)
        if node.city is not None:
            node_attrs["city"] = node.city
        if node.gender is not None:
            node_attrs["gender"] = node.gender
        node_attrs.update(node.extra)

        G.add_node(node._id, **node_attrs)

    for edge in npg.edges:
        edge_attrs = {"label": edge.label}
        edge_attrs.update(edge.extra)
        G.add_edge(edge._src, edge._dest, **edge_attrs)

    nx.drawing.nx_pydot.write_dot(G=G, path="network.dot")
    if shutil.which("dot") is not None:
        (png_graph,) = pydot.graph_from_dot_file("network.dot")
        png_graph.write_png("network.png")


if __name__ == "__main__":
    draw_png()
