import networkx as nx
import pandas as pd
from neo4j import GraphDatabase

# ================= 配置区域 =================
URI = "bolt://localhost:7687"
AUTH = ("neo4j", "GKC20030611") #
# ===========================================

def get_driver():
    return GraphDatabase.driver(URI, auth=AUTH)

def check_connection():
    """连接检查与数据探查"""
    driver = get_driver()
    try:
        with driver.session() as session:
            count = session.run("MATCH (n) RETURN count(n) as c").single()['c']
            print(f"✅ 数据库连接成功，当前共有 {count} 个节点。")
            if count == 0:
                print("⚠️ 警告：数据库为空，后续分析将无结果。")
    except Exception as e:
        print(f"❌ 连接失败: {e}")
        return False
    finally:
        driver.close()
    return True

# =======================================================
# 1. 社交层分析：作者合作网络 (Co-Authorship)
# =======================================================
def analyze_co_authorship():
    print("\n" + "="*50)
    print("🤝 1. 社交层：作者合作网络分析 (Co-Authorship)")
    print("="*50)
    print("正在构建网络 (Author -[CO_WORK]-> Author)...")
    
    driver = get_driver()
    # 【核心逻辑】：不直接查 Paper，而是查“谁和谁一起写过文章”
    # 这将二部图 (Author-Paper) 投影为单模图 (Author-Author)
    query = """
    MATCH (a1:Author)-[:WROTE]->(p:Paper)<-[:WROTE]-(a2:Author)
    WHERE id(a1) < id(a2)
    RETURN a1.name as source, a2.name as target, count(p) as weight
    LIMIT 10000
    """
    
    G = nx.Graph()
    with driver.session() as session:
        result = session.run(query)
        for record in result:
            G.add_edge(record['source'], record['target'], weight=record['weight'])
    driver.close()
    
    if len(G.nodes) == 0:
        print("❌ 无合作数据 (可能所有论文都只有一个作者，或未导入作者信息)。")
        return

    print(f"网络规模: {len(G.nodes)} 位作者, {len(G.edges)} 组合作关系")
    
    # --- 指标计算 ---
    # 1. Degree (度): 这里代表“合作广度”。度越高，认识的同行越多。
    degree = nx.degree_centrality(G)
    
    # 2. Betweenness (中介中心度): 这里代表“学术桥梁”。
    # 这种人可能不是发文最多的，但他连接了两个不相关的圈子 (比如连接 AI 和 生物学)。
    print(">>> 正在计算中介中心度 (寻找跨界大佬)...")
    betweenness = nx.betweenness_centrality(G, k=min(len(G), 200)) # 抽样加速
    
    # 3. Clustering (聚类系数): 代表“抱团程度”。
    # 如果很高，说明这个圈子很封闭，大家互相都认识。
    clustering = nx.clustering(G)
    avg_clustering = sum(clustering.values()) / len(G)
    print(f"整体抱团系数 (Avg Clustering): {avg_clustering:.4f}")

    # --- 输出榜单 ---
    df = pd.DataFrame({
        'Author': list(G.nodes()),
        'Collaborators': [len(list(G.neighbors(n))) for n in G.nodes()], # 合作人数
        'Betweenness': [betweenness.get(n, 0) for n in G.nodes()]
    })
    
    print("\n🏆 【社交之王】(合作人数最多):")
    print(df.sort_values(by='Collaborators', ascending=False).head(5).to_string(index=False))
    
    print("\n🌉 【学术桥梁】(连接不同团队的关键人物):")
    print(df.sort_values(by='Betweenness', ascending=False).head(5).to_string(index=False))


# =======================================================
# 2. 引文层分析：论文引用网络 (Citation)
# =======================================================
# =======================================================
# 2. 引文层分析：论文引用网络 (Citation) - 修复版
# =======================================================
def analyze_citation_network():
    print("\n" + "="*50)
    print("📄 2. 引文层：论文引用网络分析 (Citation)")
    print("="*50)
    
    driver = get_driver()
    
    # --- 第一步：分析被引用的外部文献 (Reference) ---
    print("正在分析参考文献 (Paper -[CITES]-> Reference)...")
    
    # 这里的查询通常比较安全，因为 Reference 节点通常都有 text 属性
    query = """
    MATCH (p:Paper)-[:CITES]->(r:Reference)
    RETURN r.text as ref_name, count(p) as cited_count
    ORDER BY cited_count DESC
    LIMIT 20
    """
    
    data = []
    with driver.session() as session:
        result = session.run(query)
        for record in result:
            ref_name = record['ref_name']
            # 简单截断一下太长的标题，防止打印刷屏
            display_name = (ref_name[:80] + "...") if ref_name and len(ref_name) > 80 else ref_name
            
            data.append({
                'Reference Name': display_name,
                'Cited Count': record['cited_count']
            })
            
    if len(data) == 0:
        print("❌ 没有找到参考文献数据。")
    else:
        df = pd.DataFrame(data)
        print(f"\n⭐ 【被引榜单】(外部经典文献):")
        print(df.to_string(index=False))

    # --- 第二步：寻找内部互引 (Internal Citation) [报错就在这] ---
    print("\n>>> 尝试寻找内部互引 (Internal Citation)...")
    
    # 【修复点 1】Cypher 查询使用 COALESCE 防止 ID 为空
    query_internal = """
    MATCH (p1:Paper)-[:CITES]->(r:Reference)
    MATCH (p2:Paper) 
    WHERE (r.text CONTAINS p2.title OR p2.title CONTAINS r.text) AND p1 <> p2
    RETURN 
        COALESCE(p1.id, p1.title) as source, 
        COALESCE(p2.id, p2.title) as target
    LIMIT 2000
    """
    
    G_internal = nx.DiGraph()
    with driver.session() as session:
        result = session.run(query_internal)
        for record in result:
            src = record['source']
            tgt = record['target']
            
            # 【修复点 2】Python 层面双重检查，如果是 None 直接跳过
            if src and tgt:
                G_internal.add_edge(src, tgt)
            
    if len(G_internal.edges) > 0:
        print(f"✅ 发现 {len(G_internal.edges)} 条内部引用！正在计算 PageRank...")
        try:
            pr = nx.pagerank(G_internal, alpha=0.85)
            # 排序取前 5
            top_internal = sorted(pr.items(), key=lambda x: x[1], reverse=True)[:5]
            
            print("🏆 内部神作 (数据库内影响力最高的论文):")
            for pid, score in top_internal:
                print(f"- {pid[:50]}... (PR: {score:.4f})")
        except Exception as e:
            print(f"⚠️ PageRank 计算出错: {e}")
    else:
        print("⚠️ 未发现内部互引。")
        print("   (原因：你导入的这批论文之间可能刚好没有互相引用，这在小数据集下很正常。)")


# =======================================================
# 3. 概念层分析：关键词共现网络 (Keyword Co-occurrence)
# =======================================================
def analyze_keyword_network():
    print("\n" + "="*50)
    print("🔑 3. 概念层：关键词共现网络分析 (Keywords)")
    print("="*50)
    print("正在构建网络 (Keyword -[CO_OCCUR]-> Keyword)...")
    
    driver = get_driver()
    # 投影：通过 Paper 作为媒介，建立 Keyword 之间的直接联系
    query = """
    MATCH (k1:Keyword)<-[:HAS_KEYWORD]-(p:Paper)-[:HAS_KEYWORD]->(k2:Keyword)
    WHERE id(k1) < id(k2)
    RETURN k1.name as source, k2.name as target, count(p) as weight
    LIMIT 10000
    """
    
    G = nx.Graph()
    with driver.session() as session:
        result = session.run(query)
        for record in result:
            G.add_edge(record['source'], record['target'], weight=record['weight'])
    driver.close()
    
    if len(G.nodes) == 0:
        print("❌ 无关键词数据。")
        return

    print(f"网络规模: {len(G.nodes)} 个热词, {len(G.edges)} 组关联")
    
    # --- 指标计算 ---
    # 1. Weighted Degree (加权度): 
    # 不仅看连了多少个词，还看连了多少次。
    degree = dict(G.degree(weight='weight'))
    
    df = pd.DataFrame({
        'Keyword': list(G.nodes()),
        'Hotness(WeightedDegree)': [degree[n] for n in G.nodes()]
    })
    
    print("\n🔥 【绝对热点】(共现频率最高):")
    print(df.sort_values(by='Hotness(WeightedDegree)', ascending=False).head(10).to_string(index=False))

if __name__ == "__main__":
    if check_connection():
        analyze_co_authorship()
        analyze_citation_network()
        analyze_keyword_network()