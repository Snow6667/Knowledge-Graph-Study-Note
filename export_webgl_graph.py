from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import networkx as nx
from neo4j import GraphDatabase

# ===== 配置 =====
NEO4J_URI = "neo4j://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "112829GKC"

DEFAULT_REL_TYPES = [
    "AUTHORED",
    "CO_AUTHORED_WITH",
    "HAS_KEYWORD",
    "CO_OCCURS_WITH",
    "SIMILAR_TO",
    "PUBLISHED_IN",
    "IN_RESEARCH_AREA",
    "ASSOCIATED_WITH",
]

# ===== 数据结构 =====

@dataclass
class NodeRecord:
    internal_id: str
    labels: Sequence[str]
    props: Dict[str, object]
    degree: int

def pick_display_id(labels: Sequence[str], props: Dict[str, object], fallback: str) -> str:
    priorities = ["title", "name", "paper_id", "canonical", "id"]
    for key in priorities:
        value = props.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    label = labels[0] if labels else "Node"
    return f"{label}#{fallback}"

def infer_community(labels: Sequence[str], props: Dict[str, object]) -> str:
    if "ResearchArea" in labels: return str(props.get("name", "ResearchArea"))
    if "Keyword" in labels: return "Keyword"
    if "Author" in labels: return "Author"
    if "Institution" in labels: return "Institution"
    if "Paper" in labels: return "Paper"
    return labels[0] if labels else "Unknown"

# ===== Neo4j 查询 =====

def fetch_candidate_nodes(session, limit: int) -> List[NodeRecord]:
    query = """
    MATCH (n)
    RETURN
        elementId(n) AS internal_id,
        labels(n) AS labels,
        properties(n) AS props,
        COUNT { (n)--() } AS degree
    ORDER BY degree DESC
    LIMIT $limit
    """
    records = []
    for record in session.run(query, {"limit": limit}):
        records.append(NodeRecord(
            internal_id=record["internal_id"],
            labels=record["labels"],
            props=record["props"] or {},
            degree=record["degree"],
        ))
    return records

def fetch_edges_with_neighbors(
    session, core_ids: Sequence[str], neighbor_limit: int, rel_types: Optional[Sequence[str]]
) -> Tuple[Dict[str, NodeRecord], List[Tuple[str, str, str, Dict[str, object]]]]:
    if not core_ids: return {}, []
    
    parameters = {"core_ids": list(core_ids), "neighbor_limit": neighbor_limit}
    rel_filter = ""
    if rel_types:
        parameters["rel_types"] = list(rel_types)
        rel_filter = " AND type(r) IN $rel_types"

    query = f"""
    MATCH (n)
    WHERE elementId(n) IN $core_ids
    MATCH (n)-[r]-(m)
    WHERE true{rel_filter}
    WITH n, r, m, COUNT {{ (m)--() }} AS neighbor_degree
    ORDER BY neighbor_degree DESC
    WITH n, collect({{neighbor: m, rel: r, degree: neighbor_degree}})[0..$neighbor_limit] AS top_neighbors
    UNWIND top_neighbors AS entry
    WITH n, entry.neighbor AS m, entry.rel AS r
    RETURN
        elementId(n) AS src_id,
        labels(n) AS src_labels,
        properties(n) AS src_props,
        elementId(m) AS dst_id,
        labels(m) AS dst_labels,
        properties(m) AS dst_props,
        type(r) AS rel_type,
        properties(r) AS rel_props,
        COUNT {{ (m)--() }} AS dst_degree
    """

    nodes: Dict[str, NodeRecord] = {}
    edges: List[Tuple[str, str, str, Dict[str, object]]] = []

    for record in session.run(query, parameters):
        src_id = record["src_id"]
        dst_id = record["dst_id"]
        
        if src_id not in nodes:
            nodes[src_id] = NodeRecord(src_id, record["src_labels"], record["src_props"] or {}, 0)
        
        if dst_id not in nodes:
            nodes[dst_id] = NodeRecord(dst_id, record["dst_labels"], record["dst_props"] or {}, record["dst_degree"])
            
        edges.append((src_id, dst_id, record["rel_type"], record["rel_props"] or {}))

    return nodes, edges

# ===== 图处理 =====

def build_graph(edges) -> nx.Graph:
    G = nx.Graph()
    for src, dst, rel_type, rel_props in edges:
        weight = float(rel_props.get("common_keyword_count") or rel_props.get("count") or rel_props.get("weight") or 1.0)
        if G.has_edge(src, dst):
            G[src][dst]["weight"] += weight
        else:
            G.add_edge(src, dst, weight=weight, type=rel_type)
    return G

def safe_scale_values(values: Dict[str, float]) -> Dict[str, float]:
    """
    【强制修复】将所有节点大小强制压缩到 1.0 到 5.0 之间。
    不管你是9000度还是1度，最大只能显示为5。
    """
    if not values: return {}
    
    # 强制截断：极值处理
    # 使用开方缩放 (Sqrt) 比对数缩放更适合视觉体积感
    # 并且硬性规定：最小1，最大5
    
    new_values = {}
    for k, v in values.items():
        # 这里是一个经验公式：基础大小1 + log(v)*0.5
        # 即使 v=10000, log(10000)≈9.2, size≈5.6，不会变成巨大的多面体
        size = 1.0 + math.log(v + 1) * 0.5
        if size > 6.0: size = 6.0 # 绝对封顶
        new_values[k] = size
        
    return new_values

# ===== HTML 生成 =====

def generate_html_content(graph_json_str: str) -> str:
    return f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>AI for Science - 3D Knowledge Graph</title>
    <style> body {{ margin: 0; background-color: #000011; }} </style>
    <script src="https://cdn.jsdelivr.net/npm/3d-force-graph/dist/3d-force-graph.min.js"></script>
</head>
<body>
    <div id="3d-graph"></div>
    <script>
        const gData = {graph_json_str};

        const Graph = ForceGraph3D()
        (document.getElementById('3d-graph'))
            .graphData(gData)
            .nodeResolution(32)  // 【关键修复】设置为32，保证球体圆润，没有棱角
            .nodeAutoColorBy('community') 
            .nodeLabel(node => `${{node.labels[0]}}: ${{node.name}}`) 
            .nodeVal('size')     // 这里直接读取Python计算好的安全尺寸(1~6)
            .linkWidth(link => 0.5) // 线条细一点，不挡视线
            .linkOpacity(0.3)
            .backgroundColor('#000011');
            
        // 点击聚焦
        Graph.onNodeClick(node => {{
            const distance = 40;
            const distRatio = 1 + distance/Math.hypot(node.x, node.y, node.z);
            Graph.cameraPosition(
                {{ x: node.x * distRatio, y: node.y * distRatio, z: node.z * distRatio }},
                node, 3000
            );
        }});
    </script>
</body>
</html>
    """

def export_graph(args) -> None:
    # 1. Neo4j 读取
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    with driver.session() as session:
        candidates = fetch_candidate_nodes(session, args.core_candidate_limit)
        core_ids = [n.internal_id for n in candidates]
        neighbor_nodes, raw_edges = fetch_edges_with_neighbors(
            session, core_ids, args.neighbors_per_core, args.rel_types
        )
    driver.close()

    # 2. 构建图
    all_nodes_map = {node.internal_id: node for node in candidates}
    all_nodes_map.update(neighbor_nodes)
    
    G = build_graph(raw_edges)
    if len(G) == 0:
        print("Warning: No edges found.")
        return

    # 3. 计算大小
    pagerank = nx.pagerank(G, weight="weight")
    degrees = dict(G.degree(weight="weight"))
    core_set = set(sorted(pagerank, key=pagerank.get, reverse=True)[:args.core_keep])
    
    # 【调用新的安全缩放函数】
    size_map = safe_scale_values(pagerank)

    # 4. 导出数据
    nodes_payload = []
    valid_node_ids = set(G.nodes())
    
    for nid in valid_node_ids:
        if nid not in all_nodes_map: continue
        node = all_nodes_map[nid]
        nodes_payload.append({
            "id": nid,
            "name": pick_display_id(node.labels, node.props, nid),
            "labels": list(node.labels),
            "community": infer_community(node.labels, node.props),
            "size": size_map.get(nid, 1.0), # 读取安全尺寸
            "degree": degrees.get(nid, 0),
            "is_core": nid in core_set
        })

    links_payload = []
    for u, v, data in G.edges(data=True):
        links_payload.append({
            "source": u,
            "target": v,
            "type": data.get("type", "RELATED"),
            "weight": data.get("weight", 1.0)
        })

    full_payload = {"nodes": nodes_payload, "links": links_payload}
    
    # 5. 写文件
    json_str = json.dumps(full_payload, ensure_ascii=False)
    html_content = generate_html_content(json_str)
    
    out_path = args.output.with_suffix('.html')
    out_path.write_text(html_content, encoding="utf-8")
    print(f"🎉 最终修复版网页已生成: {out_path.resolve()}")
    print(f"   (已强制磨皮 + 强制缩小核心节点体积)")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("graph_webgl.html"))
    parser.add_argument("--core-candidate-limit", type=int, default=300)
    parser.add_argument("--core-keep", type=int, default=120)
    parser.add_argument("--neighbors-per-core", type=int, default=40)
    parser.add_argument("--rel-types", nargs="*", default=DEFAULT_REL_TYPES)
    args = parser.parse_args()
    export_graph(args)

if __name__ == "__main__":
    main()