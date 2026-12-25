#!/usr/bin/env python3
"""Validate a Markdown note against the handwritten-study-notes style.

Checks:
  1. Code fences are balanced.
  2. No code block exceeds --max-code lines (default 15).
  3. Every Markdown table has consistent column counts.
  4. Every "###" knowledge block contains the four required fields:
     一句话 / 例 / 易错 / 考法  (unless --skip-fields is given).

Usage:
  python check_note.py path/to/note.md
  python check_note.py notes/*.md --max-code 12
  python check_note.py note.md --skip-fields

Exit code 0 = pass, 1 = issues found.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REQUIRED_FIELDS = ("一句话", "例", "易错", "考法")


def check_file(path: Path, max_code: int, check_fields: bool) -> int:
    issues = 0
    lines = path.read_text(encoding="utf-8").split("\n")

    # 1) fence parity + 2) code block length
    fences = [i for i, l in enumerate(lines, 1) if l.strip().startswith("```")]
    if len(fences) % 2:
        print(f"[{path.name}] 代码围栏数为奇数（{len(fences)}），存在未闭合代码块")
        issues += 1

    in_code = False
    start = 0
    lang = ""
    for i, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("```"):
            if not in_code:
                in_code, start, lang = True, i, s[3:].strip()
            else:
                in_code = False
                body = i - start - 1
                if body > max_code:
                    print(
                        f"[{path.name}] 第 {start} 行代码块 {body} 行 > {max_code}"
                        f"（语言={lang or '无'}）"
                    )
                    issues += 1

    # 3) table column consistency (skip code blocks)
    in_code = False
    in_table = False
    ncol = 0
    for i, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("```"):
            in_code = not in_code
            in_table = False
            continue
        if in_code:
            continue
        if s.startswith("|"):
            c = s.replace("\\|", "").count("|")
            if not in_table:
                in_table, ncol = True, c
            elif c != ncol:
                print(f"[{path.name}] 第 {i} 行表格列数 {c} ≠ 表头 {ncol}")
                issues += 1
        else:
            in_table = False

    # 4) required fields per ### block
    if check_fields:
        in_code = False
        headings: list[tuple[int, str]] = []
        for i, l in enumerate(lines, 1):
            s = l.strip()
            if s.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            if re.match(r"^###\s+", l):
                headings.append((i, l))
        for idx, (ln, h) in enumerate(headings):
            end = headings[idx + 1][0] - 1 if idx + 1 < len(headings) else len(lines)
            block = "\n".join(lines[ln:end])
            missing = [f for f in REQUIRED_FIELDS if f"**{f}**" not in block]
            if missing:
                print(
                    f"[{path.name}] 第 {ln} 行块《{h.strip()}》缺字段："
                    f"{'、'.join(missing)}"
                )
                issues += 1

    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", help="Markdown 文件路径")
    ap.add_argument("--max-code", type=int, default=15, help="代码块最大行数（默认 15）")
    ap.add_argument("--skip-fields", action="store_true", help="跳过 一句话/例/易错/考法 字段检查")
    args = ap.parse_args()

    total = 0
    for f in args.files:
        p = Path(f)
        if not p.exists():
            print(f"[跳过] 文件不存在：{p}")
            continue
        total += check_file(p, args.max_code, not args.skip_fields)

    if total:
        print(f"\n共 {total} 处问题，请修正。")
        return 1
    print("OK：围栏、表格、代码长度、块字段全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
