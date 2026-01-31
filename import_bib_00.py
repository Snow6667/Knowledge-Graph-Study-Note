import re
from neo4j import GraphDatabase
import bibtexparser

# ===== Neo4j 连接配置（根据你的实际情况修改）=====
NEO4J_URI = "neo4j://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "GKC20030611"

# 指向新的 bib 文件
BIB_FILE_PATH = r"c:\\Users\\Administrator\\Desktop\\WOS-KG-TEST\\WOS-TEST-KG-00.bib"

# 是否在导入前清空数据库（包含所有节点和约束）
RESET_DATABASE_BEFORE_IMPORT = True


def normalize_whitespace(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def split_authors(author_field: str):
    """按 Web of Science BibTeX 格式切分作者列表。"""
    if not author_field:
        return []
    parts = [a.strip() for a in author_field.split(" and ") if a.strip()]
    return parts


def split_keywords(keywords_field: str):
    """按分号/逗号切分关键词。"""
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
    """根据标志位选择是否清空整个数据库（危险操作）。"""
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
            # BibTeX 的 key，例如 WOS:001308581200087
            bib_key = entry.get("ID") or entry.get("id")
            unique_id = entry.get("unique-id") or entry.get("Unique-ID")
            paper_id = unique_id or bib_key
            if not paper_id:
                continue

            title = normalize_whitespace(entry.get("title") or entry.get("Title"))
            year = entry.get("year") or entry.get("Year")
            doi = entry.get("doi") or entry.get("DOI")
            abstract = normalize_whitespace(entry.get("abstract") or entry.get("Abstract"))
            wos_type = entry.get("type") or entry.get("Type")
            pages = entry.get("pages") or entry.get("Pages")

            # 期刊 / 会议 名称（统一叫 Venue）
            journal = entry.get("journal") or entry.get("Journal")
            booktitle = entry.get("booktitle") or entry.get("Booktitle")
            series = entry.get("series") or entry.get("Series")

            venue_name = journal or booktitle or series
            if journal:
                venue_type = "Journal"
            elif booktitle:
                venue_type = "Conference"
            else:
                venue_type = "Venue"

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
                    p.doi = $doi,
                    p.abstract = $abstract,
                    p.type = $type,
                    p.pages = $pages
                """,
                {
                    "paper_id": paper_id,
                    "title": title,
                    "year": year,
                    "doi": doi,
                    "abstract": abstract,
                    "type": wos_type,
                    "pages": pages,
                },
            )

            # 3. Venue 节点及关系（期刊或会议）
            if venue_name:
                session.run(
                    """
                    MERGE (v:Venue {name: $name})
                    SET v.venue_type = $venue_type
                    MERGE (p:Paper {paper_id: $paper_id})-[:PUBLISHED_IN]->(v)
                    """,
                    {
                        "name": venue_name,
                        "venue_type": venue_type,
                        "paper_id": paper_id,
                    },
                )

            # 4. 作者节点和关系
            for author_name in authors:
                session.run(
                    """
                    MERGE (a:Author {name: $name})
                    MERGE (a)-[:AUTHORED]->(p:Paper {paper_id: $paper_id})
                    """,
                    {"name": author_name, "paper_id": paper_id},
                )

            # 5. 关键词节点和关系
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

    driver.close()
    print(f"导入完成，总共导入 {count} 篇文献。")


if __name__ == "__main__":
    import_bib_to_neo4j()
