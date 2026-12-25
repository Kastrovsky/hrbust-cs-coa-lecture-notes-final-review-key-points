#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""锚点对账：检查 Markdown 里的相对链接文件在不在、#锚点能不能对上标题。

为什么需要：复习类文件的价值全在"点一下就到那一题"。链接文字写对了、
文件也打开了，但锚点 slug 差一个字符，就只会落在文件头部——肉眼完全看不出来。

用法：
    python anchor_audit.py 某份.md                # 查单文件（含它指向的目标）
    python anchor_audit.py --root 备考            # 递归查整个目录
    python anchor_audit.py --file a.md -v        # 打印每条链接的落点

退出码：0 全部通过；1 有问题。
"""

import argparse
import os
import re
import sys
import unicodedata

LINK = re.compile(r"\[[^\]]*\]\((?!https?:|mailto:)([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s")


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


def headings(path):
    with open(path, encoding="utf-8") as fh:
        return [line.lstrip("#").strip() for line in fh.read().split("\n")
                if HEADING.match(line)]


def audit(path, verbose=False):
    """返回 (ok 数, 问题列表)。问题形如 (类型, 链接原文, 说明)。"""
    with open(path, encoding="utf-8") as fh:
        body = fh.read()
    base = os.path.dirname(path)
    problems, ok = [], 0
    self_heads = {slug(h) for h in headings(path)}
    for m in LINK.finditer(body):
        target = m.group(1)
        if target.startswith("#"):                      # 页内跳转
            if target[1:] in self_heads:
                ok += 1
            else:
                problems.append(("本文件锚点", target, "本文件里没有这个标题"))
            continue
        fpart, _, anchor = target.partition("#")
        tpath = os.path.normpath(os.path.join(base, fpart))
        if not os.path.exists(tpath):
            problems.append(("文件不存在", fpart, ""))
            continue
        if not anchor:
            ok += 1
            continue
        if anchor in {slug(h) for h in headings(tpath)}:
            ok += 1
            if verbose:
                print("OK  ", target)
        else:
            problems.append(("锚点失配", target, "目标文件没有该标题 slug"))
    return ok, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?", help="单个 md 文件")
    ap.add_argument("--root", help="递归扫描目录")
    ap.add_argument("--file", dest="file2", help="同位置参数，便于管道")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    targets = []
    if args.file or args.file2:
        targets = [args.file or args.file2]
    elif args.root:
        for root, _, files in os.walk(args.root):
            for name in sorted(files):
                if name.endswith(".md"):
                    targets.append(os.path.join(root, name))
    else:
        ap.print_help()
        return 2

    total_ok, total_bad = 0, 0
    for path in targets:
        ok, problems = audit(path, args.verbose)
        total_ok += ok
        total_bad += len(problems)
        if problems:
            print("✗ %s（%d 条链接有问题）" % (path, len(problems)))
            for kind, target, why in problems:
                print("   - [%s] %s %s" % (kind, target, why))
    print("链接 %d 条通过 ｜ 问题 %d 条" % (total_ok, total_bad))
    return 1 if total_bad else 0


if __name__ == "__main__":
    sys.exit(main())
