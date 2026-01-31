"""Assemble an AI-for-Science dataset with required bibliographic columns.

This script parses the AI-FOR-SCIENCE-DATA*.bib files located in the same
folder and constructs a pandas DataFrame that always contains at least the
following fields:

    citation, abstract, authors, affiliations, title, journal, year

Additional metadata columns are preserved when available (e.g. keywords, DOI,
research areas). By default the script only prints a short summary; set
SAVE_DATASET = True to also persist the merged data as a CSV file.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List

import pandas as pd

REQUIRED_COLUMNS = [
    "citation",
    "abstract",
    "authors",
    "affiliations",
    "title",
    "journal",
    "year",
]

OPTIONAL_COLUMNS = [
    "doi",
    "keywords",
    "research-areas",
    "type",
    "pages",
    "month",
    "volume",
    "number",
    "publisher",
]

SAVE_DATASET = False
OUTPUT_FILENAME = "ai_for_science_dataset.csv"


def parse_bibtex(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        print(f"Warning: {path.name} 不存在")
        return []

    text = path.read_text(encoding="utf-8", errors="ignore")
    entries = re.split(r"\n@", text)

    parsed: List[Dict[str, str]] = []
    for entry in entries:
        entry = entry.strip()
        if not entry:
            continue

        fields: Dict[str, str] = {}
        curr_key: str | None = None
        curr_val: List[str] = []

        for raw_line in entry.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if "=" in line:
                if curr_key is not None:
                    fields[curr_key] = " ".join(curr_val).strip("{}, ")

                key, value = line.split("=", 1)
                curr_key = key.strip().lower()
                value = value.strip()
                if value.endswith(","):
                    value = value[:-1]
                curr_val = [value]
            else:
                if curr_key is not None:
                    curr_val.append(line.strip("{}, "))

        if curr_key is not None:
            fields[curr_key] = " ".join(curr_val).strip("{}, ")

        if "title" in fields:
            parsed.append(fields)

    return parsed


def load_bibtex_batch(paths: Iterable[Path]) -> pd.DataFrame:
    records: List[Dict[str, str]] = []
    for path in paths:
        parsed = parse_bibtex(path)
        if parsed:
            print(f"Parsed {len(parsed):>4} entries from {path.name}")
            records.extend(parsed)
        else:
            print(f"Warning: {path.name} 未解析到记录")

    df = pd.DataFrame(records)
    if df.empty:
        print("No entries parsed. Check that the BibTeX files are present.")
    return df


def clean_series(series: pd.Series, default: str = "") -> pd.Series:
    return (
        series.fillna(default)
        .astype(str)
        .str.replace("{", "", regex=False)
        .str.replace("}", "", regex=False)
        .str.strip()
    )


def build_dataset(df: pd.DataFrame) -> pd.DataFrame:
    result = pd.DataFrame(index=df.index)

    result["title"] = clean_series(df.get("title", ""))
    result["year"] = pd.to_numeric(df.get("year"), errors="coerce")
    result["journal"] = clean_series(df.get("journal", ""))
    result["authors"] = clean_series(df.get("author", ""))
    result["affiliations"] = clean_series(df.get("affiliations", ""))
    result["abstract"] = clean_series(df.get("abstract", ""))

    citation_series = None
    for candidate in ["times-cited", "times cited", "times_cited", "citation", "citations"]:
        if candidate in df.columns:
            citation_series = df[candidate]
            break
    if citation_series is None:
        citation_series = pd.Series([None] * len(df), index=df.index)
    result["citation"] = pd.to_numeric(citation_series, errors="coerce")

    for col in OPTIONAL_COLUMNS:
        if col in df.columns:
            result[col] = clean_series(df[col])

    ordered_cols = REQUIRED_COLUMNS + [c for c in result.columns if c not in REQUIRED_COLUMNS]
    return result[ordered_cols]


def main() -> None:
    project_root = Path.cwd()
    bib_paths = [project_root / f"AI-FOR-SCIENCE-DATA{i}.bib" for i in range(1, 6)]

    print("正在解析文件...")
    raw_df = load_bibtex_batch(bib_paths)
    if raw_df.empty:
        return

    dataset = build_dataset(raw_df)
    print(f"构建完成：{len(dataset)} 条记录，字段数 {len(dataset.columns)}")
    print("必要字段:", REQUIRED_COLUMNS)
    print("全部字段:", list(dataset.columns))
    print("示例数据:")
    print(dataset.head(5))

    if SAVE_DATASET:
        output_path = project_root / OUTPUT_FILENAME
        dataset.to_csv(output_path, index=False, encoding="utf-8")
        print(f"✅ 已保存到 {output_path}")
    else:
        print("（未启用保存，如需写入 CSV 请将 SAVE_DATASET 设为 True）")


if __name__ == "__main__":
    main()
