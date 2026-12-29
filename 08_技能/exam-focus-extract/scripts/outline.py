#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""作业大纲 + 锚点清单：把"第几道大题"换算成"详解题号"，并给出可直接粘贴的锚点。

为什么需要：老师说「第二次作业第 4 道大题」，卷子上并没有写"第 4 道大题"——
详解里的题号是连续编的（填空 1–5、选择 6–10、解答 11–16），
两者靠"解答题按出现顺序第 k 道"换算。换算错一位，整份重点题单就全错，
而且链接还能点开（落在别的题上），是最难发现的一类错。

用法：
    python outline.py 作业详解                    # 列每份详解的 题型段 → 题号 → 锚点
    python outline.py 作业详解 --section 解答      # 只看某类题型段
    python outline.py 作业详解 --big                # 只列"大题"（解答/计算/证明）的第 k 道 → 题号

约定（可改，改了就能用在别的课程）：
  * 题型段标题形如 `## 一、填空题` / `### （三）解答题` / `### （四）证明题`
  * 题目标题形如 `### 题12 ……` / `#### 题12 ……`
  * "大题" = 标题含 解答 / 计算 / 证明 的段
"""

import argparse
import os
import re
import sys
import unicodedata

SECTION = re.compile(r"^(#{2,3})\s*[（(\[一二三四五六]?[）)\]]?\s*[一二三四五六]?[、.．]?\s*(.+)$")
QUESTION = re.compile(r"^#{3,4}\s*题\s*(\d+)\s*(.*)$")
BIG = ("解答", "计算", "证明")


def slug(text):
    """Gitee/GitHub 同款锚点算式：小写 → 只留 字母/数字/组合记号 与 - _ → 空格折成 -（不合并连字符）。"""
    t = text.strip().lower()
    out = []
    for ch in t:
        if ch == " ":
            out.append("-")
            continue
        if ch in "-_":
            out.append(ch)
            continue
        if unicodedata.category(ch)[0] in "LNM":
            out.append(ch)
    return "".join(out)


def parse(path):
    """返回 [(段名, [(题号, 标题, 锚点)])]。"""
    sections, cur = [], ("（未分段）", [])
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            m = QUESTION.match(line)
            if m:
                title = "题%s %s" % (m.group(1), m.group(2))
                cur[1].append((int(m.group(1)), title, slug(line.lstrip("#").strip())))
                continue
            ms = SECTION.match(line)
            if ms and len(ms.group(1)) <= 3 and "题" not in ms.group(2)[:2]:
                name = ms.group(2).strip()
                if name and not name.startswith("核心公式"):
                    sections.append(cur)
                    cur = (name, [])
    sections.append(cur)
    return [(n, qs) for n, qs in sections if qs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", help="详解所在目录")
    ap.add_argument("--big", action="store_true",
                    help="按「第 k 道大题 → 题号」换算（不带该开关则按分段原样列）")
    args = ap.parse_args()

    files = [os.path.join(args.root, f) for f in sorted(os.listdir(args.root))
             if f.endswith(".md") and f != "README.md"]
    if not files:
        print("目录里没有 md 文件")
        return 2
    for path in files:
        print("== %s" % os.path.basename(path))
        secs = parse(path)
        if not args.big:
            for name, qs in secs:
                print("  [%s]" % name)
                for no, title, anchor in qs:
                    print("      题%-2d  %-46s  #%s" % (no, title[:46], anchor))
            continue
        big, rest = [], []
        for name, qs in secs:
            (big if any(b in name for b in BIG) else rest).extend(qs)
        if not big:                             # 整份都没有 解答/计算/证明 段名：题号即大题号
            for no, title, anchor in rest:
                print("  大题%-2d  →  题%-2d   %-46s  #%s" % (no, no, title[:46], anchor))
            continue
        k = 0
        for no, title, anchor in big:
            k += 1
            print("  大题%-2d  →  题%-2d   %-46s  #%s" % (k, no, title[:46], anchor))
        for no, title, anchor in rest:          # 没归到 解答/计算/证明 段的题（试卷里的题5、题6 等）
            print("  未归段  →  题%-2d   %-46s  #%s" % (no, title[:46], anchor))
    return 0


if __name__ == "__main__":
    sys.exit(main())
