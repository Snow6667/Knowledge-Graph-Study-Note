import networkx as nx
import plotly.graph_objects as go
from neo4j import GraphDatabase
import math
# ================= 配置区域 =================
URI = "bolt://localhost:7687"
AUTH = ("neo4j", "GKC20030611") # ⚠️ 修改密码
# ===========================================


def check_database_status(driver):
    with driver.session() as session:
        count = session.run("MATCH (n) RETURN count(n) as c").single()['c']
        if count == 0:
            print("❌ 数据库为空，请先运行导入脚本！")
            return False
    return True

def get_graph_data():
    driver = GraphDatabase.driver(URI, auth=AUTH)
    if not check_database_status(driver): return nx.Graph()

    G = nx.Graph()
    # 依然抓取前 1000 条，保证数据量
    query = """
    MATCH (n)-[r]->(m) 
    RETURN 
        COALESCE(n.id, n.name) as source_id, 
        COALESCE(m.id, m.name) as target_id, 
        labels(n) as source_label, 
        labels(m) as target_label
    LIMIT 1000
    """
    
    print("1. 正在读取数据...")
    with driver.session() as session:
        result = session.run(query)
        for record in result:
            src = record['source_id']
            tgt = record['target_id']
            if src and tgt:
                s_lab = record['source_label'][0] if record['source_label'] else "Unknown"
                t_lab = record['target_label'][0] if record['target_label'] else "Unknown"
                G.add_node(src, group=s_lab)
                G.add_node(tgt, group=t_lab)
                G.add_edge(src, tgt)
    
    driver.close()
    print(f"✅ 读取成功：{len(G.nodes)} 个节点。")
    return G

def plot_3d_fixed(G):
    if len(G.nodes) == 0:
        print("❌ 数据为空")
        return

    print("2. 正在计算均匀布局...")
    # k=0.6: 稍微调大斥力，让均匀的点散得开一点，不要挤在一起
    pos = nx.spring_layout(G, dim=3, seed=42, k=0.6)

    # === 构建连线 ===
    edge_x, edge_y, edge_z = [], [], []
    for edge in G.edges():
        x0, y0, z0 = pos[edge[0]]
        x1, y1, z1 = pos[edge[1]]
        edge_x.extend([x0, x1, None])
        edge_y.extend([y0, y1, None])
        edge_z.extend([z0, z1, None])

    edge_trace = go.Scatter3d(
        x=edge_x, y=edge_y, z=edge_z,
        mode='lines',
        # 线条设置得非常细、非常淡，避免喧宾夺主
        line=dict(color='rgba(255, 255, 255, 0.2)', width=0.8), 
        hoverinfo='none'
    )

    # === 构建节点 ===
    node_x, node_y, node_z = [], [], []
    node_color = []
    node_text = []
    
    # 颜色映射：保持鲜艳的区分
    color_map = {'Keyword': 1, 'Author': 0.6, 'Paper': 0.3, 'Journal': 0}

    for node in G.nodes():
        x, y, z = pos[node]
        node_x.append(x)
        node_y.append(y)
        node_z.append(z)
        
        group = G.nodes[node].get('group', 'Unknown')
        node_color.append(color_map.get(group, 0.5))
        node_text.append(f"{group}: {node}")

    node_trace = go.Scatter3d(
        x=node_x, y=node_y, z=node_z,
        mode='markers',
        marker=dict(
            size=5,                 # 【关键修改】统一固定为 5px，不再随权重变化
            color=node_color,
            colorscale='Spectral',  # 这种配色比较柔和
            opacity=1.0,            # 不透明度设为 1，让小点更清晰
            line=dict(width=0)      # 无描边
        ),
        text=node_text,
        hoverinfo='text'
    )

    # === 绘图配置 ===
    layout = go.Layout(
        title=dict(text='Knowledge Graph (Uniform Style)', font=dict(color='white', size=16)),
        template='plotly_dark',
        showlegend=False,
        margin=dict(b=0, l=0, r=0, t=40),
        scene=dict(
            xaxis=dict(showbackground=False, visible=False),
            yaxis=dict(showbackground=False, visible=False),
            zaxis=dict(showbackground=False, visible=False),
            bgcolor='black'
        )
    )

    fig = go.Figure(data=[edge_trace, node_trace], layout=layout)
    
    print("3. 生成完毕，正在打开...")
    fig.write_html("3d_graph_fixed.html")
    try:
        fig.show()
    except:
        print("请手动打开 3d_graph_fixed.html")

if __name__ == "__main__":
    G_data = get_graph_data()
    plot_3d_fixed(G_data)