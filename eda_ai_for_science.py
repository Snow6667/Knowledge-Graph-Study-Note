"""EDA helper for AI-for-Science BibTeX dumps.

Run this script from the project folder after placing
`AI-FOR-SCIENCE-DATA1.bib` ... `AI-FOR-SCIENCE-DATA5.bib` alongside it.
The script parses the BibTeX files, builds a pandas DataFrame,
and renders a quick exploratory analysis using matplotlib/seaborn.

Usage:
    python eda_ai_for_science.py
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Iterable, List

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

# -----------------------------------------------------------------------------
# BibTeX parsing utilities
# -----------------------------------------------------------------------------


def parse_bibtex(path: Path) -> List[Dict[str, str]]:
    """Parse a single BibTeX file into a list of field dictionaries.

    This parser is intentionally lightweight: it splits on entries that start
    with "@" and then collects `key = {value}` pairs. For the current dataset
    (AI-FOR-SCIENCE-DATA*.bib) this is sufficient and keeps dependencies minimal.
    """

    if not path.exists():
        return []

    # Read file contents once (ignore undecodable bytes just in case)
    text = path.read_text(encoding="utf-8", errors="ignore")
    # Split on new entries (@article, @inproceedings, ...)
    entries = re.split(r"\n@", text)

    parsed: List[Dict[str, str]] = []
    for entry in entries:
        if not entry.strip():
            continue

        fields: Dict[str, str] = {}
        curr_key: str | None = None
        curr_val: List[str] = []

        for raw_line in entry.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if "=" in line:
                # flush previous key/value when we encounter a new key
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
    """Parse multiple BibTeX files and merge the results into a DataFrame."""

    records: List[Dict[str, str]] = []
    for path in paths:
        parsed = parse_bibtex(path)
        if parsed:
            print(f"Parsed {len(parsed):>4} entries from {path.name}")
            records.extend(parsed)
        else:
            print(f"Warning: no entries found in {path.name} (file missing or empty)")

    df = pd.DataFrame(records)
    if df.empty:
        print("No entries parsed. Check that the BibTeX files are present.")
    return df


# -----------------------------------------------------------------------------
# EDA helpers
# -----------------------------------------------------------------------------


def clean_authors(author_field: str | float | None) -> str:
    if author_field is None or (isinstance(author_field, float) and pd.isna(author_field)):
        return ""
    return str(author_field).replace("{", "").replace("}", "")


def explode_authors(author_series: pd.Series) -> pd.Series:
    authors: List[str] = []
    for entry in author_series.dropna():
        authors.extend([part.strip() for part in entry.split(" and ") if part.strip()])
    return pd.Series(authors)


def clean_keywords(keyword_field: str | float | None) -> str:
    if keyword_field is None or (isinstance(keyword_field, float) and pd.isna(keyword_field)):
        return ""
    normalized = str(keyword_field).replace("{", "").replace("}", "")
    return normalized


def explode_keywords(keyword_series: pd.Series) -> pd.Series:
    keywords: List[str] = []
    for entry in keyword_series.dropna():
        # first split on ';', then on ',' to catch both cases
        parts = re.split(r"[;]", entry)
        for part in parts:
            for chunk in part.split(","):
                kw = chunk.strip().lower()
                if kw:
                    keywords.append(kw)
    return pd.Series(keywords)


def run_eda(df: pd.DataFrame) -> None:
    """Run the exploratory plots and textual summaries."""

    if df.empty:
        return

    # Basic cleaning / type coercion
    df["year"] = pd.to_numeric(df.get("year"), errors="coerce")
    df["journal"] = df.get("journal", pd.Series("UNKNOWN", index=df.index)).fillna("UNKNOWN").astype(str).str.upper()
    df["doc_type"] = df.get("type", pd.Series("UNKNOWN", index=df.index)).fillna("UNKNOWN").astype(str).str.upper()
    df["author_clean"] = df.get("author", pd.Series("", index=df.index)).apply(clean_authors)
    df["keyword_clean"] = df.get("keywords", pd.Series("", index=df.index)).apply(clean_keywords)
    df["research_area_clean"] = df.get("research-areas", pd.Series("", index=df.index)).apply(clean_keywords)
    df["month_clean"] = (
        df.get("month", pd.Series("", index=df.index))
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )
    df["author_count"] = df["author_clean"].apply(
        lambda s: len([part for part in s.split(" and ") if part.strip()]) if s else 0
    )

    print(f"DataFrame assembled: {len(df)} records")

    sns.set(style="whitegrid")
    fig, axes = plt.subplots(2, 3, figsize=(20, 12))
    axes_flat = axes.flatten()

    # Plot 1: publications per year
    year_counts = df["year"].value_counts().sort_index()
    if not year_counts.empty:
        sns.barplot(
            x=year_counts.index,
            y=year_counts.values,
            ax=axes_flat[0],
            color=sns.color_palette("Blues_d")[0],
        )
        axes_flat[0].set_title("AI for Science: Publications per Year")
        axes_flat[0].set_ylabel("Number of Papers")
        axes_flat[0].tick_params(axis="x", rotation=45)
    else:
        axes_flat[0].text(0.5, 0.5, "No year data", ha="center", va="center")
        axes_flat[0].set_axis_off()

    # Plot 2: top journals
    journal_counts = df.loc[df["journal"] != "UNKNOWN", "journal"].value_counts().head(10)
    if not journal_counts.empty:
        sns.barplot(
            y=journal_counts.index,
            x=journal_counts.values,
            ax=axes_flat[1],
            color=sns.color_palette("viridis", 8)[2],
        )
        axes_flat[1].set_title("Top 10 Journals")
        axes_flat[1].set_xlabel("Count")
    else:
        axes_flat[1].text(0.5, 0.5, "No journal data", ha="center", va="center")
        axes_flat[1].set_axis_off()

    # Plot 3: document type distribution (excludes UNKNOWN) or fall back to research areas
    doc_type_counts = df.loc[df["doc_type"] != "UNKNOWN", "doc_type"].value_counts().head(10)
    research_area_counts = explode_keywords(df["research_area_clean"]).value_counts().head(15)

    if not doc_type_counts.empty:
        sns.barplot(
            x=doc_type_counts.values,
            y=doc_type_counts.index,
            ax=axes_flat[2],
            color=sns.color_palette("mako")[0],
        )
        axes_flat[2].set_title("Document Type Distribution (Top 10)")
        axes_flat[2].set_xlabel("Count")
    elif not research_area_counts.empty:
        sns.barplot(
            x=research_area_counts.values,
            y=research_area_counts.index,
            ax=axes_flat[2],
            color=sns.color_palette("crest")[2],
        )
        axes_flat[2].set_title("Research Areas (Top 15)")
        axes_flat[2].set_xlabel("Count")
    else:
        axes_flat[2].text(0.5, 0.5, "No document type / research area data", ha="center", va="center")
        axes_flat[2].set_axis_off()

    # Plot 4: keyword frequency (top 15)
    top_keywords = explode_keywords(df["keyword_clean"]).value_counts().head(15)
    if not top_keywords.empty:
        sns.barplot(
            x=top_keywords.values,
            y=top_keywords.index,
            ax=axes_flat[3],
            color=sns.color_palette("rocket")[2],
        )
        axes_flat[3].set_title("Keyword Frequency (Top 15)")
        axes_flat[3].set_xlabel("Count")
    else:
        axes_flat[3].text(0.5, 0.5, "No keyword data", ha="center", va="center")
        axes_flat[3].set_axis_off()

    # Plot 5: top authors
    author_occurrences = explode_authors(df["author_clean"])
    top_authors = author_occurrences.value_counts().head(10)
    if not top_authors.empty:
        sns.barplot(
            x=top_authors.values,
            y=top_authors.index,
            ax=axes_flat[4],
            color=sns.color_palette("Spectral", 10)[3],
        )
        axes_flat[4].set_title("Top 10 Authors by Publication Count")
        axes_flat[4].set_xlabel("Count")
    else:
        axes_flat[4].text(0.5, 0.5, "No author data", ha="center", va="center")
        axes_flat[4].set_axis_off()

    # Plot 6: publication month distribution
    month_map = {
        "JAN": "Jan",
        "FEB": "Feb",
        "MAR": "Mar",
        "APR": "Apr",
        "MAY": "May",
        "JUN": "Jun",
        "JUL": "Jul",
        "AUG": "Aug",
        "SEP": "Sep",
        "SEPT": "Sep",
        "OCT": "Oct",
        "NOV": "Nov",
        "DEC": "Dec",
    }
    month_order = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    month_counts = df["month_clean"].map(month_map).value_counts().reindex(month_order).dropna()
    if not month_counts.empty:
        sns.barplot(
            x=month_counts.index,
            y=month_counts.values,
            ax=axes_flat[5],
            color="#c44e52",
        )
        axes_flat[5].set_title("Publication Month Distribution")
        axes_flat[5].set_ylabel("Number of Papers")
    else:
        axes_flat[5].text(0.5, 0.5, "No month data", ha="center", va="center")
        axes_flat[5].set_axis_off()

    plt.tight_layout()
    plt.show()

    print("\n=== 数据概览 ===")
    print(df.info())

    if not year_counts.empty:
        print("\n=== 发文年份统计 ===")
        print(year_counts.tail(10))

    print("\n=== Top 5 Authors ===")
    top_authors_head = top_authors.head(5) if not top_authors.empty else pd.Series(dtype=int)
    if top_authors_head.empty:
        print("No author information available")
    else:
        print(top_authors_head)

    print("\n=== Top 5 Document Types ===")
    if doc_type_counts.empty:
        print("No document type information available")
    else:
        print(doc_type_counts.head(5))

    print("\n=== Top 10 Research Areas ===")
    if research_area_counts.empty:
        print("No research area information available")
    else:
        print(research_area_counts.head(10))

    print("\n=== Top 10 Keywords ===")
    if top_keywords.empty:
        print("No keyword information available")
    else:
        print(top_keywords.head(10))

    author_count_series = df["author_count"][df["author_count"] > 0]
    if not author_count_series.empty:
        print("\n=== 作者人数统计 ===")
        print(
            pd.Series(
                {
                    "mean_authors_per_paper": author_count_series.mean(),
                    "median_authors_per_paper": author_count_series.median(),
                    "max_authors_per_paper": author_count_series.max(),
                }
            )
        )


# -----------------------------------------------------------------------------
# Script entry point
# -----------------------------------------------------------------------------


def main() -> None:
    try:
        project_root = Path(__file__).resolve().parent
    except NameError:
        project_root = Path.cwd()
    bib_paths = [project_root / f"AI-FOR-SCIENCE-DATA{i}.bib" for i in range(1, 6)]

    print("正在解析文件...")
    df = load_bibtex_batch(bib_paths)

    if df.empty:
        return

    run_eda(df)


if __name__ == "__main__":
    main()
