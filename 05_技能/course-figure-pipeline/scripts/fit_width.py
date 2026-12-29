# -*- coding: utf-8 -*-
"""fit_width.py —— 批量检查/压缩配图尺寸，并把正文图片改成可限宽的 <img>。

问题：Markdown 的 `![alt](path)` 无法限制显示大小，一张 1600 px 的课件截图
在笔记里会顶满屏；只改文件不改正文，正文里仍没有宽度信息。
做法：文件侧按上限等比缩放（默认宽 1000 / 显示高 686），正文侧换成
`<img src width alt>`，两边一起收口。

子命令
    scan  --dir 配图目录 [--md 笔记.md]     只体检，不动任何文件
    apply --dir 配图目录                    等比缩到上限内（原图覆盖，先自行备份）
    --rewrite-md 与 apply 同用              同时把 --md 里的 ![]() 换成 <img>

用法
    python fit_width.py scan --dir 集成器件配图 --md 集成器件引脚与考法速查.md
    python fit_width.py apply --dir 集成器件配图 --md 集成器件引脚与考法速查.md --rewrite-md
"""
from __future__ import annotations

import argparse
import os
import re
import sys

MAX_W = 1000
MAX_H = 686


def iter_images(d):
    for name in sorted(os.listdir(d)):
        if name.lower().endswith((".png", ".jpg", ".jpeg")):
            yield os.path.join(d, name)


def cmd_scan(args):
    from PIL import Image

    over, tall, total = [], [], 0
    for path in iter_images(args.dir):
        with Image.open(path) as im:
            w, h = im.size
        total += 1
        kb = os.path.getsize(path) / 1024
        # 文件侧只卡宽度：高度大不是文件问题，靠正文 <img width> 收显示高度
        if w > args.max_w:
            flag, tip = "超宽", "需缩到 %d" % args.max_w
            over.append((path, w, h, kb))
        elif h > args.max_h:
            flag, tip = "  高", "显示时按宽 %d 收" % max(1, round(args.max_h * w / h))
            tall.append((path, w, h, kb))
        else:
            flag, tip = "  ok", ""
        print("%-6s %-34s %5dx%-5d %7.1f KB  %s" % (flag, os.path.basename(path), w, h, kb, tip))

    print("\n共 %d 张：超宽 %d（必须缩）、高值偏大 %d（正文限高即可）、合规 %d"
          % (total, len(over), len(tall), total - len(over) - len(tall)))
    print("上限：文件宽 %d px；显示高 %d px（靠 <img width=…> 控制，不改文件）"
          % (args.max_w, args.max_h))

    if args.md and os.path.exists(args.md):
        cites = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", open(args.md, encoding="utf-8").read())
        print("正文仍是 Markdown 图片语法：%d 处（这些无法限宽，apply 后可 --rewrite-md）" % len(cites))
    return 0 if not over else 1


def cmd_apply(args):
    from PIL import Image

    changed = 0
    for path in iter_images(args.dir):
        with Image.open(path) as im:
            w, h = im.size
            if w <= args.max_w:
                continue          # 只缩宽度；高度靠正文 width 属性收，不压文件
            scale = args.max_w / w
            new = im.resize((args.max_w, max(1, round(h * scale))), Image.LANCZOS)
            before = os.path.getsize(path) / 1024
            new.save(path, optimize=True)
            print("%-34s %dx%d → %dx%d  %.1f → %.1f KB"
                  % (os.path.basename(path), w, h, new.width, new.height,
                     before, os.path.getsize(path) / 1024))
            changed += 1
    print("\n缩放 %d 张" % changed)

    if args.rewrite_md:
        if not args.md:
            print("要改正文必须给 --md", file=sys.stderr)
            return 2
        return rewrite_md(args.md, args.max_w, args.max_h)
    return 0


def rewrite_md(md_path, max_w, max_h):
    """把 ![](p) 换成 <img src="p" width="W" alt="a">；W 取实际宽与上限的较小值。"""
    from PIL import Image

    text = open(md_path, encoding="utf-8").read()
    base = os.path.dirname(os.path.abspath(md_path))
    n = 0

    def repl(m):
        nonlocal n
        alt, src = m.group(1), m.group(2)
        if src.startswith(("http://", "https://")):
            return m.group(0)
        p = os.path.join(base, src)
        if not os.path.exists(p):
            return m.group(0)          # 找不到实体就不动，免得改出裂图
        with Image.open(p) as im:
            w, h = im.size
        w = min(w, max_w, round(max_h * w / h))
        n += 1
        return '<img src="%s" width="%d" alt="%s">' % (src, w, alt)

    new = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", repl, text)
    open(md_path, "w", encoding="utf-8").write(new)
    print("正文改写 %d 处 → %s" % (n, os.path.basename(md_path)))
    return 0


def main():
    ap = argparse.ArgumentParser(description="配图尺寸体检 / 压缩 / 正文限宽")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="只体检")
    p.add_argument("--dir", required=True)
    p.add_argument("--md", help="顺便统计正文里还有多少 ![ ]() 语法")
    p.add_argument("--max-w", type=int, default=MAX_W)
    p.add_argument("--max-h", type=int, default=MAX_H)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("apply", help="等比压缩到上限内")
    p.add_argument("--dir", required=True)
    p.add_argument("--md")
    p.add_argument("--rewrite-md", action="store_true")
    p.add_argument("--max-w", type=int, default=MAX_W)
    p.add_argument("--max-h", type=int, default=MAX_H)
    p.set_defaults(func=cmd_apply)

    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
