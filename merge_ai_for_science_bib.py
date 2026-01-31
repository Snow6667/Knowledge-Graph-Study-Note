"""Merge AI-for-Science BibTeX files into a single combined .bib file.

Reads AI-FOR-SCIENCE-DATA1.bib ... AI-FOR-SCIENCE-DATA5.bib from the current
folder, normalises entry spacing, and writes all entries into one consolidated
BibTeX file. Existing formatting inside each entry is preserved.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

BIB_PATTERN = "AI-FOR-SCIENCE-DATA{}.bib"
OUTPUT_FILENAME = "ai_for_science_merged.bib"


def load_entries(path: Path) -> list[str]:
    if not path.exists():
        print(f"Warning: {path.name} 不存在，已跳过")
        return []

    text = path.read_text(encoding="utf-8", errors="ignore")
    chunks = re.split(r"(?m)^@", text)
    entries: list[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if not chunk.startswith("@"):
            chunk = "@" + chunk
        entries.append(chunk)
    return entries


def collect_entries(paths: Iterable[Path]) -> list[str]:
    all_entries: list[str] = []
    for path in paths:
        entries = load_entries(path)
        if entries:
            print(f"Collected {len(entries)} entries from {path.name}")
            all_entries.extend(entries)
    return all_entries


def write_merged_bib(entries: list[str], output_path: Path) -> None:
    output_path.write_text(
        "% Combined AI-for-Science dataset\n\n" + "\n\n".join(entries) + "\n",
        encoding="utf-8",
    )
    print(f"✅ 已生成 {output_path}，共 {len(entries)} 条记录")


def main() -> None:
    project_root = Path.cwd()
    bib_paths = [project_root / BIB_PATTERN.format(i) for i in range(1, 6)]

    entries = collect_entries(bib_paths)
    if not entries:
        print("未找到任何 BibTeX 条目，请确认文件是否存在")
        return

    output_path = project_root / OUTPUT_FILENAME
    write_merged_bib(entries, output_path)


if __name__ == "__main__":
    main()
