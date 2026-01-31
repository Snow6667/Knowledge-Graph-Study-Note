"""Analyze the imported AI-for-Science Neo4j graph with NetworkX metrics."""
from __future__ import annotations

import argparse
import statistics
from pathlib import Path
from typing import Dict, Iterable, Optional

import networkx as nx
import pandas as pd
from neo4j import GraphDatabase

NEO4J_URI = "neo4j://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "112829GKC"

DEFAULT_SAMPLE_FOR_BETWEENNESS = 500


def _format_node(node: str, G: nx.Graph | nx.DiGraph) -> str:
    labels = G.nodes[node].get("labels", [])
    label_str = "|".join(labels) if labels else "-"
    return f"{node} ({label_str})"


def _top_by_label(
    metric: Dict[str, float],
    G: nx.Graph | nx.DiGraph,
    label: str,
    top_n: int = 5,
) -> list[tuple[str, float]]:
    candidates = [
        (node, metric_val)
        for node, metric_val in metric.items()
        if label in G.nodes[node].get("labels", [])
    ]
    return sorted(candidates, key=lambda x: x[1], reverse=True)[:top_n]


def pick_display_id(labels: Iterable[str], props: Dict[str, object], fallback: str) -> str:
    priorities = [
        "paper_id",
        "id",
        "name",
        "title",
        "canonical",
    ]
    for key in priorities:
        value = props.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    label = next(iter(labels), "Node")
    return f"{label}#{fallback}"


def load_graph(directed: bool, relationship_types: Optional[list[str]] = None) -> nx.Graph:
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    G: nx.Graph | nx.DiGraph
    G = nx.DiGraph() if directed else nx.Graph()

    with driver.session() as session:
        node_records = session.run("MATCH (n) RETURN id(n) AS internal_id, labels(n) AS labels, properties(n) AS props")
        id_lookup: Dict[int, str] = {}
        for record in node_records:
            internal_id = record["internal_id"]
            labels = record["labels"]
            props = record["props"] or {}
            display_id = pick_display_id(labels, props, str(internal_id))
            node_key = f"{display_id}::{'|'.join(labels)}"
            id_lookup[internal_id] = node_key
            G.add_node(node_key, labels=labels, **props)

        if relationship_types:
            query = (
                "MATCH (n)-[r]->(m) WHERE type(r) IN $types "
                "RETURN id(n) AS src, id(m) AS dst, type(r) AS type, properties(r) AS props"
            )
            edge_records = session.run(query, {"types": relationship_types})
        else:
            edge_records = session.run(
                "MATCH (n)-[r]->(m) RETURN id(n) AS src, id(m) AS dst, type(r) AS type, properties(r) AS props"
            )

        for record in edge_records:
            src_key = id_lookup.get(record["src"])
            dst_key = id_lookup.get(record["dst"])
            if not src_key or not dst_key:
                continue
            rel_type = record["type"]
            rel_props = record["props"] or {}
            edge_attrs = {"type": rel_type, **rel_props}
            if G.is_multigraph():
                G.add_edge(src_key, dst_key, **edge_attrs)  # type: ignore[arg-type]
            else:
                if G.has_edge(src_key, dst_key):
                    G[src_key][dst_key].setdefault("types", set()).add(rel_type)
                else:
                    edge_attrs["types"] = {rel_type}
                    G.add_edge(src_key, dst_key, **edge_attrs)

    driver.close()
    return G


def summarize_graph(G: nx.Graph | nx.DiGraph) -> None:
    print("\n===== Graph Overview =====")
    print(f"Nodes: {G.number_of_nodes():,}")
    print(f"Edges: {G.number_of_edges():,}")
    density = nx.density(G)
    print(f"Density: {density:.6f}")

    if isinstance(G, nx.DiGraph):
        components = list(nx.weakly_connected_components(G))
    else:
        components = list(nx.connected_components(G))
    print(f"Connected components: {len(components):,}")
    if components:
        largest = max(components, key=len)
        print(f"Largest component size: {len(largest):,} nodes")

    degrees = dict(G.degree())
    degree_values = list(degrees.values())
    mean_degree = statistics.mean(degree_values) if degree_values else 0
    print(f"Average degree: {mean_degree:.2f}")

    top_degree = sorted(degrees.items(), key=lambda x: x[1], reverse=True)[:10]
    print("\nTop nodes by degree:")
    for node, deg in top_degree:
        labels = G.nodes[node].get("labels", [])
        print(f"  - {node} ({'|'.join(labels)}): degree {deg}")

    print("\n===== Centrality Metrics =====")
    degree_centrality = nx.degree_centrality(G)
    top_degree_centrality = sorted(degree_centrality.items(), key=lambda x: x[1], reverse=True)[:10]
    print("Top degree-central nodes:")
    for node, value in top_degree_centrality:
        print(f"  - {_format_node(node, G)}: {value:.4f}")

    sample_k = min(DEFAULT_SAMPLE_FOR_BETWEENNESS, len(G))
    betweenness = nx.betweenness_centrality(G, k=sample_k, seed=42) if len(G) > 1000 else nx.betweenness_centrality(G)
    top_betweenness = sorted(betweenness.items(), key=lambda x: x[1], reverse=True)[:10]
    print("\nTop betweenness-central nodes (approximate):")
    for node, value in top_betweenness:
        print(f"  - {_format_node(node, G)}: {value:.4f}")

    try:
        pagerank = nx.pagerank(G if isinstance(G, nx.DiGraph) else G.to_directed(), alpha=0.85)
    except (nx.PowerIterationFailedConvergence, ZeroDivisionError):
        pagerank = {}

    if pagerank:
        top_pagerank = sorted(pagerank.items(), key=lambda x: x[1], reverse=True)[:10]
        print("\nTop PageRank hubs:")
        for node, value in top_pagerank:
            print(f"  - {_format_node(node, G)}: {value:.4f}")

    bridging = {}
    if isinstance(G, nx.DiGraph):
        undirected = G.to_undirected()
    else:
        undirected = G
    try:
        bridging = nx.bridging_centrality(undirected)
    except Exception:
        bridging = {}

    if bridging:
        top_bridging = sorted(bridging.items(), key=lambda x: x[1], reverse=True)[:10]
        print("\nTop bridging-central nodes (connectors between communities):")
        for node, value in top_bridging:
            print(f"  - {_format_node(node, G)}: {value:.4f}")

    if not isinstance(G, nx.DiGraph):
        clustering = nx.clustering(G)
        avg_cluster = statistics.mean(clustering.values()) if clustering else 0
        print(f"\nAverage clustering coefficient: {avg_cluster:.4f}")

    if pagerank:
        for focus_label in ("Paper", "Author"):
            label_top = _top_by_label(pagerank, G, focus_label)
            if label_top:
                print(f"\nTop PageRank nodes among {focus_label}s:")
                for node, value in label_top:
                    print(f"  - {_format_node(node, G)}: {value:.4f}")

    if bridging:
        for focus_label in ("Paper", "Author"):
            label_top = _top_by_label(bridging, G, focus_label)
            if label_top:
                print(f"\nTop bridging nodes among {focus_label}s:")
                for node, value in label_top:
                    print(f"  - {_format_node(node, G)}: {value:.4f}")

    metrics_df = pd.DataFrame(
        {
            "node": list(G.nodes()),
            "degree": [degrees[n] for n in G.nodes()],
            "degree_centrality": [degree_centrality[n] for n in G.nodes()],
            "betweenness": [betweenness.get(n, 0.0) for n in G.nodes()],
            "pagerank": [pagerank.get(n, 0.0) for n in G.nodes()],
            "bridging": [bridging.get(n, 0.0) for n in G.nodes()],
        }
    )
    metrics_path = Path("network_metrics_summary.csv")
    metrics_df.sort_values("degree", ascending=False).to_csv(metrics_path, index=False)
    print(f"\nSaved node metrics to {metrics_path.resolve()}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load Neo4j graph into NetworkX and compute metrics.")
    parser.add_argument("--directed", action="store_true", help="Treat the graph as directed (default: undirected).")
    parser.add_argument(
        "--relationship-types",
        nargs="*",
        help="Filter to specific relationship types (e.g., AUTHORED HAS_KEYWORD). Default: all relationships.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    G = load_graph(directed=args.directed, relationship_types=args.relationship_types)
    summarize_graph(G)


if __name__ == "__main__":
    main()
