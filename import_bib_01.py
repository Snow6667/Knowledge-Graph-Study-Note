import bibtexparser
from neo4j import GraphDatabase

# ================= 配置区域 (请修改这里) =================
# 1. 你的 bib 文件名 (请确保文件在同一文件夹下)
FILE_PATH = 'wos-test-kg.bib'  

# 2. Neo4j 连接信息 (默认地址，只需改密码)
URI = "neo4j://127.0.0.1:7687"
AUTH = ("neo4j", "GKC20030611") 
# =======================================================

def clean_text(text):
    """清理字符串：去除大括号、换行和首尾空格"""
    if not text: return ""
    return text.replace('{', '').replace('}', '').replace('\n', ' ').strip()

def get_field(entry, keys):
    """辅助函数：尝试获取多个可能的字段名"""
    for k in keys:
        if k in entry: return entry[k]
        if k.lower() in entry: return entry[k.lower()]
        if k.upper() in entry: return entry[k.upper()]
    return None

def import_data(tx, entry):
    # 1. 获取核心字段
    paper_id = get_field(entry, ['ID', 'wos-id'])
    title = clean_text(get_field(entry, ['Title', 'title']))
    
    if not paper_id or not title: return

    # 2. 创建 Paper 节点
    tx.run("""
        MERGE (p:Paper {id: $id})
        SET p.title = $title, p.year = $year, p.abstract = $abstract
    """, id=paper_id, title=title, 
       year=clean_text(get_field(entry, ['Year', 'year'])),
       abstract=clean_text(get_field(entry, ['Abstract', 'abstract'])))


    # 3. 处理作者 (建立 WROTE 关系)
    author_str = get_field(entry, ['Author', 'author'])
    if author_str:
        authors = author_str.split(' and ')
        for auth in authors:
            name = clean_text(auth)
            tx.run("""
                MATCH (p:Paper {id: $id})
                MERGE (a:Author {name: $name})
                MERGE (a)-[:WROTE]->(p)
            """, id=paper_id, name=name)

    # 4. 处理关键词 (建立 HAS_KEYWORD 关系)
    kw_str = get_field(entry, ['Keywords', 'keywords', 'Keywords-Plus'])
    if kw_str:
        kws = kw_str.replace(',', ';').split(';') 
        for kw in kws:
            kw_clean = clean_text(kw).lower()
            if kw_clean:
                tx.run("""
                    MATCH (p:Paper {id: $id})
                    MERGE (k:Keyword {name: $kw})
                    MERGE (p)-[:HAS_KEYWORD]->(k)
                """, id=paper_id, kw=kw_clean)

def enrich_graph(session):
    """
    【图谱增强】创建隐性关系，让图看起来“连成一片”
    """
    print("\n🚀 正在进行图谱增强 (计算合作与共现)...")

    # 1. 建立作者合作网络
    print("   - 构建作者合作关系 [:CO_AUTHORED] ...")
    session.run("""
        MATCH (a1:Author)-[:WROTE]->(p:Paper)<-[:WROTE]-(a2:Author)
        WHERE id(a1) < id(a2)
        MERGE (a1)-[:CO_AUTHORED]-(a2)
    """)

    # 2. 建立关键词共现网络
    print("   - 构建关键词共现关系 [:CO_OCCURRED] ...")
    session.run("""
        MATCH (k1:Keyword)<-[:HAS_KEYWORD]-(p:Paper)-[:HAS_KEYWORD]->(k2:Keyword)
        WHERE id(k1) < id(k2)
        MERGE (k1)-[r:CO_OCCURRED]-(k2)
        ON CREATE SET r.count = 1
        ON MATCH SET r.count = r.count + 1
    """)
    
    # 3. 计算节点权重 (修复了报错的部分)
    # 使用 COUNT { (n)--() } 替代旧的 size((n)--())
    print("   - 计算节点权重 (Degree)...")
    session.run("""
        MATCH (n)
        SET n.size = COUNT { (n)--() } 
    """)

def main():
    try:
        with open(FILE_PATH, encoding='utf-8') as f:
            parser = bibtexparser.bparser.BibTexParser(common_strings=True)
            db = parser.parse_file(f)
            print(f"✅ 读取到 {len(db.entries)} 条数据")
    except Exception as e:
        print(f"❌ 读取文件失败: {e}")
        return

    driver = GraphDatabase.driver(URI, auth=AUTH)
    
    with driver.session() as session:
        # 1. 导入数据
        for entry in db.entries:
            session.execute_write(import_data, entry)
        
        # 2. 增强图谱
        enrich_graph(session)

    driver.close()
    print("\n🎉 全部完成！去 Neo4j 看看吧！")

if __name__ == "__main__":
    main()