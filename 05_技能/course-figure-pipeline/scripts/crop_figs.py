# -*- coding: utf-8 -*-
"""crop_figs.py —— 从课件 PDF 按"分数坐标"裁图，并配一个"像素法量内容区段"的辅助命令。

为什么坐标用分数而不是像素：换 DPI、换渲染尺寸都不用改配置，重跑产物一字不差。
为什么要有 measure：裁图坐标靠肉眼猜会反复返工（一张施密特图改过 5 轮），
量出"内容在第几段"再填数字，一次到位。

子命令
    crop    --config figs.json              按配置批量裁图
    measure --pdf 课件.pdf --page 66       打印该页横向/纵向内容区段（分数）
    measure --image 某图.png               同上，用于裁完复核有没有带进多余面板

配置格式见 examples/figs.json。依赖：pymupdf、Pillow、numpy。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

INK = 200          # 灰度低于此值算"墨"
INK_RATIO = 0.004  # 该行墨点数超过宽度的 0.4% 才算有内容，滤掉扫描噪点与细边框
GAP_PX = 12        # 相邻两段之间空白超过 12 px 就切成两段


def load_gray_from_pdf(pdf_path, page_no, dpi=100):
    import pymupdf

    doc = pymupdf.open(pdf_path)
    pix = doc[page_no - 1].get_pixmap(dpi=dpi)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    doc.close()
    if pix.n >= 3:
        arr = arr[:, :, :3].mean(axis=2)
    return arr[:, :, 0] if arr.ndim == 3 else arr


def load_gray_from_image(path):
    from PIL import Image

    return np.asarray(Image.open(path).convert("L"), dtype=np.float32)


def bands(gray, axis, min_ratio=INK_RATIO, gap=GAP_PX):
    """返回 [(起, 止)] 的像素区段。axis=0 按行（纵向），axis=1 按列（横向）。"""
    ink = gray < INK
    prof = ink.sum(axis=1 if axis == 0 else 0)
    span = gray.shape[1] if axis == 0 else gray.shape[0]
    on = prof > max(3, span * min_ratio)

    out, start, last = [], None, None
    for i, flag in enumerate(on):
        if flag:
            if start is None:
                start = i
            elif i - last > gap:
                out.append((start, last))
                start = i
            last = i
    if start is not None:
        out.append((start, last))
    return out


def cmd_measure(args):
    if args.pdf:
        gray = load_gray_from_pdf(args.pdf, args.page, args.dpi)
        label = "%s p%d" % (os.path.basename(args.pdf), args.page)
    else:
        gray = load_gray_from_image(args.image)
        label = os.path.basename(args.image)
    h, w = gray.shape
    print("%s  %dx%d px" % (label, w, h))
    for name, axis, total in (("纵向(行)", 0, h), ("横向(列)", 1, w)):
        segs = bands(gray, axis)
        print("  %s 共 %d 段：" % (name, len(segs)))
        for a, b in segs:
            print("      %.3f ~ %.3f   （%d~%d px，%d px 高）"
                  % (a / total, b / total, a, b, b - a + 1))
    print("\n取 wanted 段的首尾填进 box 的 T/B（纵向）或 L/R（横向），"
          "两侧各留 0.005~0.01 的余量，避免切到线。")
    return 0


def cmd_crop(args):
    cfg_path = os.path.abspath(args.config)
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    root = args.root or os.path.dirname(cfg_path)
    pdf_dir = os.path.join(root, cfg.get("pdf_dir", "PDF"))
    out_dir = args.out or os.path.join(root, cfg.get("out_dir", "figs"))
    os.makedirs(out_dir, exist_ok=True)
    max_w = args.max_w or cfg.get("max_w", 1000)
    dpi = cfg.get("dpi", 220)

    import pymupdf
    from PIL import Image, ImageDraw

    docs, done = {}, 0
    for job in cfg["jobs"]:
        key = job["pdf"]
        if key not in docs:
            docs[key] = pymupdf.open(os.path.join(pdf_dir, cfg["pdfs"][key]))
        page = docs[key][job["page"] - 1]
        r = page.rect
        L, T, R, B = job["box"]
        clip = pymupdf.Rect(r.x0 + L * r.width, r.y0 + T * r.height,
                            r.x0 + R * r.width, r.y0 + B * r.height)
        pix = page.get_pixmap(dpi=dpi, clip=clip)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

        # 涂白：擦掉裁框里混进来的孤立标签/相邻面板残片。坐标同样是全页分数坐标
        for w in job.get("wipes") or []:
            ImageDraw.Draw(img).rectangle([
                (w[0] - L) / (R - L) * img.width, (w[1] - T) / (B - T) * img.height,
                (w[2] - L) / (R - L) * img.width, (w[3] - T) / (B - T) * img.height,
            ], fill=(255, 255, 255))

        if img.width > max_w:
            img = img.resize((max_w, round(img.height * max_w / img.width)), Image.LANCZOS)

        # 线稿转 256 色调色板，体积能小一个量级（176 KB → 28 KB）
        out = os.path.join(out_dir, job["name"] + ".png")
        img.convert("P", palette=Image.ADAPTIVE, colors=256).save(out, optimize=True)
        print("%-24s p%-4d %4dx%-4d %5.1f KB  %s"
              % (job["name"], job["page"], img.width, img.height,
                 os.path.getsize(out) / 1024, os.path.basename(out)))
        done += 1

    for d in docs.values():
        d.close()
    print("\n完成 %d 张 → %s" % (done, out_dir))
    return 0


def main():
    ap = argparse.ArgumentParser(description="课件 PDF 裁图 / 内容区段测量")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("crop", help="按配置批量裁图")
    p.add_argument("--config", required=True)
    p.add_argument("--root", help="题库/课件根目录（默认取 config 所在目录）")
    p.add_argument("--max-w", type=int, help="覆盖配置里的宽度上限")
    p.add_argument("--out", help="覆盖配置里的输出目录")
    p.set_defaults(func=cmd_crop)

    p = sub.add_parser("measure", help="量内容区段（定裁剪框用）")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--pdf")
    g.add_argument("--image")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--dpi", type=int, default=100)
    p.set_defaults(func=cmd_measure)

    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
