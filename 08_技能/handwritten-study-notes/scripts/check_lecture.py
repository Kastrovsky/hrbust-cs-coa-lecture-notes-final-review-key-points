#!/usr/bin/env python3
"""Validate a Markdown lecture note against the "五段式讲义型" structure.

适用于任何学科：只检查结构，不关心内容是数学还是别的。

Checks:
  1. 代码围栏成对（mermaid / 其他）。
  2. 七段骨架齐全：## 〇 一 二 三 四 五 六 七。
  3. 第二节里每个 "### 2.x" 知识块含 A–E 五段（#### A. / B. / C. / D. / E.）。
     全缺 = warning（可能是辅助块，如"分位数怎么查"）；缺 1–4 段 = error。
  4. <details> 与 </details> 数量相等。
  5. 表格每行列数一致。
  6. "#### E. 考法"下的表含"星级"列。
  7. "## 七、自测"之后必须有 <details> 折叠答案。

Usage:
  python check_lecture.py note.md
  python check_lecture.py notes/*.md --strict      # 全缺 A–E 也算错
  python check_lecture.py note.md --max-code 30   # 代码块行数上限

Exit code 0 = 通过（warning 不算失败），1 = 有 error。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SECTIONS = ["〇", "一", "二", "三", "四", "五", "六", "七"]
PARTS = ["A", "B", "C", "D", "E", "F"]
PART_RE = re.compile(r"^####\s*([A-F])\s*[\.．、]")
H2_RE = re.compile(r"^##\s+(.*)$")
H3_RE = re.compile(r"^###\s+(.*)$")
KNOW_RE = re.compile(r"^###\s*2\.\d+")
# 允许缺 A–E 的辅助块关键词（标题里出现即降级为 warning）
AUX_WORDS = ("符号", "分位数", "补遗", "速查", "小结", "附")


class Report:
    def __init__(self, name: str) -> None:
        self.name = name
        self.errors = 0
        self.warnings = 0

    def err(self, msg: str) -> None:
        print(f"[{self.name}] 错误：{msg}")
        self.errors += 1

    def warn(self, msg: str) -> None:
        print(f"[{self.name}] 提醒：{msg}")
        self.warnings += 1


def strip_fences(lines: list[str]) -> list[bool]:
    """返回每行是否在代码块内（含围栏行本身）。"""
    inside = [False] * len(lines)
    in_code = False
    for i, l in enumerate(lines):
        if l.strip().startswith("```"):
            inside[i] = True
            in_code = not in_code
            continue
        inside[i] = in_code
    return inside


def check(path: Path, max_code: int, strict: bool) -> Report:
    rep = Report(path.name)
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    in_code = strip_fences(lines)

    # 1) 围栏成对 + 代码块长度
    fences = [i for i, l in enumerate(lines) if l.strip().startswith("```")]
    if len(fences) % 2:
        rep.err(f"代码围栏数为奇数（{len(fences)}），存在未闭合代码块")
    for k in range(0, len(fences) - 1, 2):
        body = fences[k + 1] - fences[k] - 1
        if body > max_code:
            rep.warn(f"第 {fences[k] + 1} 行起的代码块 {body} 行 > {max_code}")

    # 2) 七段骨架
    h2 = [(i, m.group(1).strip()) for i, l in enumerate(lines)
          if not in_code[i] and (m := H2_RE.match(l))]
    titles = [t for _, t in h2]
    for sec in SECTIONS:
        if not any(t.startswith(sec + "、") or t.startswith(sec + ".") for t in titles):
            rep.err(f"缺少二级标题「## {sec}、…」（当前只找到：{'／'.join(titles[:8])}）")

    # 3) ### 2.x 块内的 A–E
    h3 = [(i, m.group(1).strip()) for i, l in enumerate(lines)
          if not in_code[i] and (m := H3_RE.match(l))]
    if not h3:
        rep.err("没有任何 ### 知识块")
    for idx, (ln, title) in enumerate(h3):
        if not KNOW_RE.match("### " + title):
            continue
        end = h3[idx + 1][0] if idx + 1 < len(h3) else len(lines)
        body = lines[ln:end]
        found = set()
        for l in body:
            m = PART_RE.match(l.strip())
            if m:
                found.add(m.group(1))
        missing = [p for p in PARTS if p not in found]
        if not missing:
            continue
        is_aux = any(w in title for w in AUX_WORDS)
        msg = f"第 {ln + 1} 行《{title}》缺段：{'、'.join(missing)}"
        if len(found) == 0:
            if strict and not is_aux:
                rep.err(msg + "（A–E 全缺）")
            else:
                rep.warn(msg + "（A–E 全缺，若是辅助块可忽略）")
        else:
            rep.err(msg)

    # 4) <details> 配对
    n_open = text.count("<details>")
    n_close = text.count("</details>")
    if n_open != n_close:
        rep.err(f"<details> {n_open} 个 ≠ </details> {n_close} 个")

    # 5) 表格列数一致
    in_tbl = False
    ncol = 0
    for i, l in enumerate(lines):
        if in_code[i]:
            in_tbl = False
            continue
        s = l.strip()
        if s.startswith("|"):
            c = s.replace("\\|", "").count("|")
            if not in_tbl:
                in_tbl, ncol = True, c
            elif c != ncol:
                rep.err(f"第 {i + 1} 行表格列数 {c} ≠ 表头 {ncol}")
        else:
            in_tbl = False

    # 6) E 段考法表含"星级"
    for i, l in enumerate(lines):
        if in_code[i] or not l.strip().startswith("#### F"):
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip().startswith("|"):
            if lines[j].strip().startswith("#"):
                break
            j += 1
        if j < len(lines) and lines[j].strip().startswith("|"):
            if "星级" not in lines[j]:
                rep.err(f"第 {j + 1} 行考法表缺「星级」列")
        else:
            rep.err(f"第 {i + 1} 行 E 段之后没有表格")

    # 7) 自测后有折叠答案
    idx7 = next((i for i, t in h2 if t.startswith("七")), None)
    if idx7 is not None:
        tail = "\n".join(lines[idx7:])
        if "<details>" not in tail:
            rep.err("「七、自测」之后没有 <details> 折叠答案")

    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description="校验五段式讲义结构")
    ap.add_argument("files", nargs="+", help="Markdown 文件路径")
    ap.add_argument("--max-code", type=int, default=30, help="代码块最大行数（默认 30，mermaid 也算）")
    ap.add_argument("--strict", action="store_true", help="A–E 全缺也算错误")
    args = ap.parse_args()

    total_err = total_warn = 0
    for f in args.files:
        p = Path(f)
        if not p.exists():
            print(f"[跳过] 文件不存在：{p}")
            continue
        rep = check(p, args.max_code, args.strict)
        total_err += rep.errors
        total_warn += rep.warnings

    print()
    if total_err:
        print(f"共 {total_err} 处错误、{total_warn} 处提醒，请修正。")
        return 1
    print(f"OK：骨架、A–E、折叠、表格、考法表、自测全部通过（{total_warn} 处提醒）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
