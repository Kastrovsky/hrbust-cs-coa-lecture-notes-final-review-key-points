#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查项目内 Markdown 文件的相对路径链接是否指向真实存在的文件。

背景：随机数学笔记与「高数」知识库之间靠相对路径互相跳转，一旦重命名或
移动文件，链接会静默失效（点开变空白），而 Markdown 预览不会报错。
本脚本把这类死链一次性列出。

用法：
    python check_links.py                    # 检查当前目录（含子目录）全部 .md
    python check_links.py --root D:\\path    # 指定根目录
    python check_links.py --only 高数        # 只检查某个子目录

退出码：0 全部有效；1 存在失效链接。
"""

import io
import os
import re
import sys

# 匹配 [文字](目标)，目标里允许中文、空格与转义括号
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
# 只认以常见文件扩展名结尾的目标（可带 #锚点）。
# 必须过滤：LaTeX 的换行标记 `\\[1mm](2-z)^2` 会被上面的正则误当成链接，
# 而它没有扩展名，据此可以排除。
TARGET_RE = re.compile(r"\.(md|markdown|png|jpe?g|gif|svg|pdf|txt|csv|xlsx?|html?|pptx?)(#.*)?$", re.I)
# 跳过外链与页内锚点
SKIP_PREFIX = ("http://", "https://", "mailto:", "#", "ftp://")


def iter_markdown(root, only=None):
    """遍历 root 下所有 .md 文件，可按子目录名过滤。"""
    for dirpath, dirnames, filenames in os.walk(root):
        # 跳过隐藏目录与版本控制目录
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        rel_dir = os.path.relpath(dirpath, root)
        if only and not (rel_dir == only or rel_dir.startswith(only + os.sep) or only in rel_dir):
            continue
        for name in sorted(filenames):
            if name.lower().endswith(".md"):
                yield os.path.join(dirpath, name)


def read(path):
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            with io.open(path, encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, OSError):
            continue
    return ""


def check_file(path):
    """返回该文件里的失效链接列表 [(行号, 原始目标, 解析后路径)]。"""
    text = read(path)
    if not text:
        return []
    base = os.path.dirname(path)
    bad = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in LINK_RE.finditer(line):
            target = m.group(1)
            if target.startswith(SKIP_PREFIX):
                continue
            if not TARGET_RE.search(target):
                continue
            # 去掉锚点再判断文件是否存在
            clean = target.split("#", 1)[0]
            if not clean:
                continue
            # URL 解码（链接里偶有 %20 之类）
            try:
                from urllib.parse import unquote

                clean = unquote(clean)
            except Exception:
                pass
            resolved = os.path.normpath(os.path.join(base, clean.replace("/", os.sep)))
            if not os.path.exists(resolved):
                bad.append((lineno, target, resolved))
    return bad


def main():
    argv = sys.argv[1:]
    root = os.getcwd()
    if "--root" in argv:
        root = argv[argv.index("--root") + 1]
    only = None
    if "--only" in argv:
        only = argv[argv.index("--only") + 1]

    total_files = 0
    dead = []
    for path in iter_markdown(root, only):
        total_files += 1
        for lineno, target, resolved in check_file(path):
            dead.append((os.path.relpath(path, root), lineno, target, resolved))

    print("扫描目录：", root)
    print("Markdown 文件数：", total_files)
    print("-" * 60)
    if not dead:
        print("全部相对链接均有效。")
        return 0

    print("失效链接 %d 处：" % len(dead))
    cur = None
    for rel, lineno, target, resolved in dead:
        if rel != cur:
            print("\n[%s]" % rel)
            cur = rel
        print("  第 %-4d 行  %s" % (lineno, target))
        print("            -> %s" % resolved)
    return 1


if __name__ == "__main__":
    sys.exit(main())
