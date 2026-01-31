import re
from neo4j import GraphDatabase
import bibtexparser

# ===== Neo4j 连接配置（请根据你的实际情况修改） =====
NEO4J_URI = "neo4j://127.0.0.1:7687"  # 如果你的 Neo4j 地址/端口不同，请改这里
NEO4J_USER = "neo4j"                 # 修改为你的 Neo4j 用户名
NEO4J_PASSWORD = "GKC20030611"     # 修改为你的 Neo4j 密码

# Bib 文件路径（当前项目目录下）
BIB_FILE_PATH = r"c:\\Users\\Administrator\\Desktop\\WOS-KG-TEST\\wos-test-kg.bib"

# 是否在导入前清空图数据库并删除所有约束（危险操作）
RESET_DATABASE_BEFORE_IMPORT = True


def normalize_whitespace(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def split_authors(author_field: str):
    """按 Web of Science 导出的 Author 格式切分作者列表。

    典型格式：
    'Giray, Louie' 或 'Lee, Jeong Hyun and Shin, Jaeseung'
    用 ' and ' 分隔。
    """
    if not author_field:
        return []
    parts = [a.strip() for a in author_field.split(" and ") if a.strip()]
    return parts


def split_keywords(keywords_field: str):
    """切分关键词字段，支持以 ';' 或 ',' 分隔。"""
    if not keywords_field:
        return []

    tmp = re.split(r"[;]", keywords_field)
    result = []
    for t in tmp:
        for kw in t.split(","):
            kw = kw.strip()
            if kw:
                result.append(kw)
    return result


def reset_database(driver):
    if not RESET_DATABASE_BEFORE_IMPORT:
        return

    print("⚠️ 正在清空 Neo4j 数据库并删除所有约束...")
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
        constraints = session.run("SHOW CONSTRAINTS")
        for record in constraints:
            name = record.get("name")
            if not name:
                continue
            session.run(f"DROP CONSTRAINT `{name}` IF EXISTS")
    print("Neo4j 数据库已清空。")


def import_bib_to_neo4j():
    # 1. 解析 bib 文件
    print(f"读取 Bib 文件: {BIB_FILE_PATH}")
    with open(BIB_FILE_PATH, "r", encoding="utf-8") as f:
        bib_database = bibtexparser.load(f)

    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    print("连接 Neo4j...")
    reset_database(driver)

    count = 0
    with driver.session() as session:
        for entry in bib_database.entries:
            # BibTeX 的 key，例如 WOS:001004173700002
            bib_key = entry.get("ID") or entry.get("id")

            # Web of Science 导出里的 Unique-ID 更稳定
            unique_id = entry.get("unique-id") or entry.get("Unique-ID")

            paper_id = unique_id or bib_key
            if not paper_id:
                # 如果两者都没有，就跳过
                continue

            title = normalize_whitespace(entry.get("title") or entry.get("Title"))
            year = entry.get("year") or entry.get("Year")
            journal = entry.get("journal") or entry.get("Journal")
            doi = entry.get("doi") or entry.get("DOI")
            abstract = normalize_whitespace(entry.get("abstract") or entry.get("Abstract"))
            wos_type = entry.get("type") or entry.get("Type")

            # 作者与关键词
            author_field = entry.get("author") or entry.get("Author")
            authors = split_authors(author_field)

            keywords_field = entry.get("keywords") or entry.get("Keywords")
            keywords = split_keywords(keywords_field)

            # 2. 创建 Paper 节点
            session.run(
                """
                MERGE (p:Paper {paper_id: $paper_id})
                SET p.title = $title,
                    p.year = $year,
                    p.journal = $journal,
                    p.doi = $doi,
                    p.abstract = $abstract,
                    p.type = $type
                """,
                {
                    "paper_id": paper_id,
                    "title": title,
                    "year": year,
                    "journal": journal,
                    "doi": doi,
                    "abstract": abstract,
                    "type": wos_type,
                },
            )

            # 3. 作者节点和关系
            for author_name in authors:
                session.run(
                    """
                    MERGE (a:Author {name: $name})
                    MERGE (a)-[:AUTHORED]->(p:Paper {paper_id: $paper_id})
                    """,
                    {"name": author_name, "paper_id": paper_id},
                )

            # 4. 关键词节点和关系
            for kw in keywords:
                session.run(
                    """
                    MERGE (k:Keyword {name: $name})
                    MERGE (p:Paper {paper_id: $paper_id})-[:HAS_KEYWORD]->(k)
                    """,
                    {"name": kw, "paper_id": paper_id},
                )

            count += 1
            if count % 100 == 0:
                print(f"已导入 {count} 篇文献...")
        # 5. 基于共享关键词构建 Paper-Paper 相似关系
        print("开始基于共享关键词构建 Paper-Paper SIMILAR_TO 关系（共同关键词数 ≥ 2）...")
        result = session.run(
            """
            MATCH (p1:Paper)-[:HAS_KEYWORD]->(k:Keyword)<-[:HAS_KEYWORD]-(p2:Paper)
            WHERE p1.paper_id < p2.paper_id
            WITH p1, p2, collect(DISTINCT k.name) AS commonKeywords, count(DISTINCT k) AS commonCount
            WHERE commonCount >= 2
            MERGE (p1)-[r:SIMILAR_TO]->(p2)
            SET r.common_keywords = commonKeywords,
                r.common_keyword_count = commonCount
            RETURN count(r) AS relCount
            """
        )
        rel_count_record = result.single()
        rel_count = rel_count_record["relCount"] if rel_count_record else 0
        print(f"SIMILAR_TO 关系创建完成，共 {rel_count} 条。")

    driver.close()
    print(f"导入完成，总共导入 {count} 篇文献。")


if __name__ == "__main__":
    import_bib_to_neo4j()
