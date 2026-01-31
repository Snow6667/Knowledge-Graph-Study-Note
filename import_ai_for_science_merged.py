"""Import the merged AI-for-Science BibTeX dataset into Neo4j."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Iterable, Optional, Sequence, Set, Tuple

import bibtexparser
from neo4j import GraphDatabase
from neo4j.exceptions import ConstraintError

# ===== Neo4j connection configuration =====
NEO4J_URI = "neo4j://127.0.0.1:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "112829GKC"

# ===== Defaults =====
DEFAULT_BIB_NAME = "ai_for_science_merged.bib"
RESET_DATABASE_BY_DEFAULT = True
MIN_COMMON_KEYWORDS_DEFAULT = 2
PROGRESS_EVERY = 200


# Canonicalization rules for keywords to reduce duplicate concepts
KEYWORD_CANONICAL_MAP = {
    "artificial intelligence": "artificial intelligence",
    "ai": "artificial intelligence",
    "artificial intelligence (ai)": "artificial intelligence",
}

KEYWORD_LABEL_MAP = {
    "artificial intelligence": "Artificial Intelligence",
}

INSTITUTION_STOPWORDS = {
    "university",
    "university of",
    "institute",
    "college",
    "laboratory",
    "school",
    "department",
}


def canonicalize_keyword(raw: str) -> Tuple[str, str]:
    lowered = raw.lower()
    canonical = KEYWORD_CANONICAL_MAP.get(lowered, lowered)
    label = KEYWORD_LABEL_MAP.get(canonical, raw)
    return canonical, label


def normalize_whitespace(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def first_non_empty(values: Sequence[Optional[str]]) -> Optional[str]:
    for value in values:
        cleaned = normalize_whitespace(value)
        if cleaned:
            return cleaned
    return None


def get_first_field(entry: dict, *candidates: str) -> Optional[str]:
    for candidate in candidates:
        variants = {
            candidate,
            candidate.lower(),
            candidate.upper(),
            candidate.replace("-", "_")
            .replace(" ", "_")
            .replace("__", "_").lower(),
            candidate.replace("-", "_")
            .replace(" ", "_")
            .replace("__", "_"),
        }
        for variant in variants:
            if variant in entry:
                return entry[variant]
    return None


def split_authors(author_field: Optional[str]) -> list[str]:
    if not author_field:
        return []
    authors: list[str] = []
    for raw_author in author_field.split(" and "):
        cleaned = normalize_whitespace(raw_author)
        if cleaned:
            authors.append(cleaned)
    return authors


def split_keywords(keywords_field: Optional[str]) -> list[Tuple[str, str]]:
    if not keywords_field:
        return []
    keywords: list[Tuple[str, str]] = []
    for part in re.split(r"[;\n]", keywords_field):
        cleaned = normalize_whitespace(part)
        if cleaned:
            canonical, label = canonicalize_keyword(cleaned)
            keywords.append((canonical, label))
    return keywords


def split_multi_value(field_value: Optional[str]) -> list[str]:
    if not field_value:
        return []
    values: list[str] = []
    for part in re.split(r"[;\n]", field_value):
        cleaned = normalize_whitespace(part)
        if cleaned:
            values.append(cleaned)
    return values


def normalize_institution(name: str) -> Optional[str]:
    lowered = name.lower()
    stripped = lowered.strip(",. ")
    if not stripped:
        return None
    if stripped in INSTITUTION_STOPWORDS:
        return None
    # Remove leading stopword phrases like "university of" if no specific name follows
    tokens = stripped.split()
    if len(tokens) <= 2 and stripped.startswith("university"):
        return None
    return name


def determine_venue(entry: dict) -> tuple[Optional[str], Optional[str]]:
    journal = normalize_whitespace(get_first_field(entry, "journal"))
    booktitle = normalize_whitespace(get_first_field(entry, "booktitle"))
    series = normalize_whitespace(get_first_field(entry, "series"))

    if journal:
        return journal, "Journal"
    if booktitle:
        return booktitle, "Conference"
    if series:
        return series, "Series"
    group_author = normalize_whitespace(get_first_field(entry, "book-group-author"))
    if group_author:
        return group_author, "Collection"
    return None, None


def reset_database(driver) -> None:
    print("⚠️ Resetting Neo4j database (deleting all nodes, relationships, and constraints)...")
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
        constraints = session.run("SHOW CONSTRAINTS")
        for record in constraints:
            name = record.get("name")
            if name:
                session.run(f"DROP CONSTRAINT `{name}` IF EXISTS")
    print("✅ Database cleared.")


def ensure_constraints(session) -> None:
    constraint_statements = [
        "CREATE CONSTRAINT paper_id IF NOT EXISTS FOR (p:Paper) REQUIRE p.paper_id IS UNIQUE",
        "CREATE CONSTRAINT author_name IF NOT EXISTS FOR (a:Author) REQUIRE a.name IS UNIQUE",
        "CREATE CONSTRAINT keyword_canonical IF NOT EXISTS FOR (k:Keyword) REQUIRE k.canonical IS UNIQUE",
        "CREATE CONSTRAINT venue_name IF NOT EXISTS FOR (v:Venue) REQUIRE v.name IS UNIQUE",
        "CREATE CONSTRAINT research_area_name IF NOT EXISTS FOR (r:ResearchArea) REQUIRE r.name IS UNIQUE",
        "CREATE CONSTRAINT institution_name IF NOT EXISTS FOR (i:Institution) REQUIRE i.name IS UNIQUE",
    ]
    for statement in constraint_statements:
        session.run(statement)


def import_entry(session, entry: dict, seen_paper_ids: Set[str]) -> bool:
    paper_id = normalize_whitespace(
        first_non_empty(
            [
                get_first_field(entry, "unique-id", "wos-id", "id", "ID"),
                entry.get("ID"),
            ]
        )
    )
    if not paper_id:
        return False

    # 1. 内存去重 (Memory-level deduplication)
    if paper_id in seen_paper_ids:
        return False
    seen_paper_ids.add(paper_id)

    # 2. 数据库级检查 (Database-level check)
    # 在尝试 MERGE 之前，先快速检查数据库中是否已存在该 ID
    # 这一步可以大幅减少 ConstraintError 的发生
    result = session.run("MATCH (p:Paper {paper_id: $id}) RETURN count(p) as c", {"id": paper_id})
    if result.single()["c"] > 0:
        print(f"⚠️ Skipping duplicate paper_id in DB: {paper_id}")
        return False

    title = normalize_whitespace(get_first_field(entry, "title", "Title"))
    abstract = normalize_whitespace(get_first_field(entry, "abstract"))
    doi = normalize_whitespace(get_first_field(entry, "doi"))
    paper_type = normalize_whitespace(get_first_field(entry, "type"))
    pages = normalize_whitespace(get_first_field(entry, "pages"))
    year = normalize_whitespace(get_first_field(entry, "year"))
    month = normalize_whitespace(get_first_field(entry, "month"))

    venue_name, venue_type = determine_venue(entry)
    keywords = split_keywords(get_first_field(entry, "keywords", "keywords-plus"))
    research_areas = split_multi_value(get_first_field(entry, "research-areas", "research areas"))
    raw_affiliations = split_multi_value(get_first_field(entry, "affiliations", "affiliation"))
    affiliations = [val for val in (normalize_institution(a) for a in raw_affiliations) if val]
    authors = split_authors(get_first_field(entry, "author"))

    large_author_list = len(authors) > 200
    title_indicates_proceedings = title.lower().startswith("proceedings") or "proceedings of" in title.lower()
    if large_author_list or title_indicates_proceedings:
        print(f"⚠️ Skipping potential super paper {paper_id} ({title[:80]})")
        return False

    # 3. 执行写入，并加强异常捕获
    try:
        session.run(
            """
            MERGE (p:Paper {paper_id: $paper_id})
            ON CREATE SET 
                p.title = $title,
                p.abstract = $abstract,
                p.doi = $doi,
                p.type = $paper_type,
                p.pages = $pages,
                p.year = $year,
                p.month = $month
            ON MATCH SET
                p.title = COALESCE(p.title, $title),
                p.abstract = COALESCE(p.abstract, $abstract)
            """,
            {
                "paper_id": paper_id,
                "title": title or None,
                "abstract": abstract or None,
                "doi": doi or None,
                "paper_type": paper_type or None,
                "pages": pages or None,
                "year": year or None,
                "month": month or None,
            },
        ).consume() # .consume() 强制立即执行，以便立即捕获错误
    except ConstraintError:
        print(f"⚠️ Duplicate paper_id detected during merge, skipping: {paper_id}")
        return False
    except Exception as e:
        print(f"❌ Unexpected error importing {paper_id}: {e}")
        return False

    # 这里的关联关系建立通常不会报 ConstraintError，因为 Paper 节点已经确保存在了
    
    if venue_name:
        session.run(
            """
            MERGE (v:Venue {name: $venue_name})
            SET v.venue_type = COALESCE(v.venue_type, $venue_type)
            MERGE (p:Paper {paper_id: $paper_id})
            MERGE (p)-[:PUBLISHED_IN]->(v)
            """,
            {
                "venue_name": venue_name,
                "venue_type": venue_type or "Venue",
                "paper_id": paper_id,
            },
        )

    for author in authors:
        session.run(
            """
            MERGE (a:Author {name: $name})
            MERGE (p:Paper {paper_id: $paper_id})
            MERGE (a)-[:AUTHORED]->(p)
            """,
            {"name": author, "paper_id": paper_id},
        )

    for canonical, label in keywords:
        session.run(
            """
            MERGE (k:Keyword {canonical: $canonical})
            SET k.name = COALESCE(k.name, $label)
            MERGE (p:Paper {paper_id: $paper_id})
            MERGE (p)-[:HAS_KEYWORD]->(k)
            """,
            {"canonical": canonical, "label": label, "paper_id": paper_id},
        )

    for area in research_areas:
        session.run(
            """
            MERGE (r:ResearchArea {name: $name})
            MERGE (p:Paper {paper_id: $paper_id})
            MERGE (p)-[:IN_RESEARCH_AREA]->(r)
            """,
            {"name": area, "paper_id": paper_id},
        )

    for institution in affiliations:
        session.run(
            """
            MERGE (i:Institution {name: $name})
            MERGE (p:Paper {paper_id: $paper_id})
            MERGE (p)-[:ASSOCIATED_WITH]->(i)
            """,
            {"name": institution, "paper_id": paper_id},
        )

    return True


def create_collaboration_edges(session) -> None:
    session.run(
        """
        MATCH (p:Paper)<-[:AUTHORED]-(a1:Author)
        MATCH (p)<-[:AUTHORED]-(a2:Author)
        WHERE a1.name < a2.name
        WITH a1, a2, count(DISTINCT p) AS publications
        MERGE (a1)-[r:CO_AUTHORED_WITH]->(a2)
        SET r.publications = publications
        """
    )


def create_keyword_cooccurrence(session) -> None:
    session.run(
        """
        MATCH (p:Paper)-[:HAS_KEYWORD]->(k1:Keyword)
        MATCH (p)-[:HAS_KEYWORD]->(k2:Keyword)
        WHERE k1.canonical < k2.canonical
        WITH k1, k2, count(DISTINCT p) AS weight
        MERGE (k1)-[r:CO_OCCURS_WITH]->(k2)
        SET r.count = weight
        """
    )


def create_similarity_edges(session, min_common: int, batch_size: int = 100) -> int:
    print(f"   [Step 1] Fetching all paper IDs to batch process...")
    # 先获取所有论文的 ID
    result = session.run("MATCH (p:Paper) RETURN p.paper_id AS id")
    all_ids = [record["id"] for record in result]
    total_papers = len(all_ids)
    print(f"   [Step 2] Found {total_papers} papers. Starting batched processing (Batch Size: {batch_size})...")

    total_created = 0
    
    # 分批次遍历所有论文 ID
    for i in range(0, total_papers, batch_size):
        # 取出一批 ID (例如 0~100, 100~200...)
        batch_ids = all_ids[i : i + batch_size]
        
        # 针对这一小批论文，寻找它们的相似论文并建立关系
        # 注意：WHERE p1.paper_id < p2.paper_id 确保了关系只建立一次（无向），且不指向自己
        query = """
        UNWIND $batch_ids AS pid
        MATCH (p1:Paper {paper_id: pid})
        MATCH (p1)-[:HAS_KEYWORD]->(k:Keyword)<-[:HAS_KEYWORD]-(p2:Paper)
        WHERE p1.paper_id < p2.paper_id
        
        WITH p1, p2, count(DISTINCT k) AS commonCount, collect(k.name) as kwList
        WHERE commonCount >= $min_common
        
        MERGE (p1)-[r:SIMILAR_TO]->(p2)
        SET r.common_keyword_count = commonCount,
            r.common_keywords = kwList
        RETURN count(r) as relCount
        """
        
        try:
            # 执行这一批次的事务
            result = session.run(query, {"batch_ids": batch_ids, "min_common": min_common})
            count = result.single()["relCount"]
            total_created += count
            
            # 打印进度 (每处理1000篇打印一次)
            if (i + batch_size) % 1000 < batch_size:
                print(f"    ... Processed {min(i + batch_size, total_papers)}/{total_papers} papers. Edges created so far: {total_created}")
                
        except Exception as e:
            print(f"    ⚠️ Error in batch {i}: {e}")

    return total_created


def parse_args(default_bib: Path) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import the merged AI-for-Science BibTeX file into Neo4j.")
    parser.add_argument(
        "--bib",
        type=Path,
        default=default_bib,
        help="Path to the merged BibTeX file (default: ai_for_science_merged.bib in this folder).",
    )
    parser.add_argument(
        "--min-common-keywords",
        type=int,
        default=MIN_COMMON_KEYWORDS_DEFAULT,
        help="Minimum shared keywords required to create SIMILAR_TO relationships (default: 2).",
    )
    reset_group = parser.add_mutually_exclusive_group()
    reset_group.add_argument(
        "--reset",
        dest="reset",
        action="store_true",
        help="Reset the database before import (default).",
    )
    reset_group.add_argument(
        "--no-reset",
        dest="reset",
        action="store_false",
        help="Skip resetting the database before import.",
    )
    parser.set_defaults(reset=RESET_DATABASE_BY_DEFAULT)
    parser.add_argument(
        "--progress",
        type=int,
        default=PROGRESS_EVERY,
        help="Print progress every N imported papers (default: 200).",
    )
    return parser.parse_args()


def resolve_default_bib_path() -> Path:
    try:
        base_dir = Path(__file__).resolve().parent
    except NameError:
        base_dir = Path.cwd()
    return base_dir / DEFAULT_BIB_NAME


def main() -> None:
    default_bib = resolve_default_bib_path()
    args = parse_args(default_bib)
    bib_path = args.bib

    if not bib_path.is_file():
        raise FileNotFoundError(f"BibTeX file not found: {bib_path}")

    print(f"📚 Loading BibTeX file: {bib_path}")
    with bib_path.open("r", encoding="utf-8") as handle:
        parser = bibtexparser.bparser.BibTexParser(common_strings=True)
        bib_database = parser.parse_file(handle)

    total_entries = len(bib_database.entries)
    print(f"✅ Parsed {total_entries} entries from BibTeX.")

    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    if args.reset:
        reset_database(driver)

    imported = 0
    with driver.session() as session:
        ensure_constraints(session)
        seen_paper_ids: Set[str] = set()
        for entry in bib_database.entries:
            if import_entry(session, entry, seen_paper_ids):
                imported += 1
                if imported % args.progress == 0:
                    print(f"   … imported {imported} papers")

        print("🔄 Building collaboration edges…")
        create_collaboration_edges(session)
        print("🔄 Building keyword co-occurrence edges…")
        create_keyword_cooccurrence(session)
        print("🔄 Building paper similarity edges…")
        similar_count = create_similarity_edges(session, args.min_common_keywords)

    driver.close()

    print("🎉 Import complete.")
    print(f"   Papers imported: {imported}")
    print(f"   SIMILAR_TO relationships created: {similar_count}")


if __name__ == "__main__":
    main()
