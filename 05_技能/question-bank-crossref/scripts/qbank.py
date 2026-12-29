# -*- coding: utf-8 -*-
"""qbank.py —— 题库题号索引 / 定位 / 引用校验（零依赖，仅标准库）

为什么需要它：给"知识点"标"题库出处"时，靠人眼数行必错（行号≠题号、
换页、解析段落夹在题与题之间）。本脚本先把每一行映射到它所属的题号，
再在这种映射上做检索与比对，题号永远来自映射而非人眼。

三个子命令
    index                打印每套卷/册的题号全集（"题库到底有哪些题"）
    locate "关键词"       检索，把命中行翻译成题号；--only-question 只留题目本体行
    verify 笔记.md        硬闸门：把笔记里所有题号引用抠出来，逐一比对是否真实存在

用法
    python qbank.py index  --config 试卷/qbank.json
    python qbank.py locate "无关项" --config 试卷/qbank.json --only-question
    python qbank.py verify 复习笔记.md --config 试卷/qbank.json

退出码：index/locate 恒为 0；verify 全有效 0、有无效引用 1、配置或文件错误 2。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

CN_NUM = "一二三四五六七八九十"

# 题型识别：标题里出现这些词就归到对应缩写
TYPE_WORDS = {
    "选择": "选",
    "填空": "填",
    "判断": "判",
    "简答": "简",
    "计算": "算",
    "分析": "析",
    "设计": "设",
}


# ---------------------------------------------------------------- 解析器


def parse_exam(path, vol, cfg):
    """真题卷式：`# 一、选择题` 定题型，其下 `## 3.` 定小题号。

    返回 [(行号, 标签)]，标签形如 01·选3 / 01·填4 / 01·三。
    大题（非选填）没有小题号，整段共用 `卷号·中文大题号`。
    """
    out = []
    big = mode = sub = None
    for lineno, line in enumerate(_read(path), 1):
        m = re.match(r"^#\s*([%s]+)、(.+)$" % CN_NUM, line)
        if m and "附" not in m.group(2) and "答案" not in m.group(2):
            big, sub = m.group(1), None
            mode = next((v for k, v in TYPE_WORDS.items() if k in m.group(2)), None)
            continue
        m = re.match(r"^##\s*(\d+)\s*[.、]", line)
        if m and mode:
            sub = m.group(1)
            out.append((lineno, "%s·%s%s" % (vol, mode, sub)))
            continue
        if big:
            out.append((lineno, "%s·%s%s" % (vol, mode, sub) if (mode and sub) else "%s·%s" % (vol, big)))
    return out


def parse_drill(path, prefix, cfg):
    """练习册式：`# 第N套` 定卷号，`### 填空 3` 定小题，`## 三、xxx` 定大题。

    返回 [(行号, 标签)]，标签形如 套1·填空2 / 套1·简答1 / 套2·三。
    小题保留题型全称（填空/简答），由 normalize 在比对时统一缩写。
    """
    out = []
    tao = sec = None
    for lineno, line in enumerate(_read(path), 1):
        m = re.match(r"^#\s*第\s*([%s\d]+)\s*套" % CN_NUM, line)
        if m:
            tao, sec = prefix + str(_cn2int(m.group(1))), None
            continue
        m = re.match(r"^##(?!#)\s*(.+)$", line)
        if m:
            sec = m.group(1)
            continue
        # 小题标题形如 `### 填空 1　基尔霍夫…`（编号后可能跟全角空格与标题）
        m = re.match(r"^###\s*([^\s\d]+)\s*(\d+)(?:\s|$)", line)
        if m and m.group(1) in TYPE_WORDS:
            out.append((lineno, "%s·%s%s" % (tao, m.group(1), m.group(2))))
            continue
        if tao and sec:
            mm = re.match(r"^([%s]+)、" % CN_NUM, sec)
            if mm:
                out.append((lineno, "%s·%s" % (tao, mm.group(1))))
    return out


PARSERS = {"exam": parse_exam, "drill": parse_drill}


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read().splitlines()


def _cn2int(s):
    s = s.strip()
    if s.isdigit():
        return int(s)
    table = {c: i + 1 for i, c in enumerate(CN_NUM)}
    if s == "十":
        return 10
    if s.startswith("十"):
        return 10 + table.get(s[1], 0)
    val = table.get(s[0], 0)
    if len(s) > 1 and s[1] == "十":
        val = val * 10 + (table.get(s[2], 0) if len(s) > 2 else 0)
    return val


# ---------------------------------------------------------------- 配置 / 索引


def load_config(path):
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg.setdefault("normalize", {"填空": "填", "简答": "简"})
    # 引用写法：[(正则, 组1=卷号前缀, 组2=题号)]
    cfg.setdefault("cite_regex", [
        r"(0[1-9])·(选\d+|填\d+|判\d+|[{}])".format(CN_NUM),
        r"(套[1-9])·(填\d+|简\d+|[{}])".format(CN_NUM[:6]),
    ])
    return cfg


def build_index(cfg, root):
    """按"卷/套"分组：返回 {卷标签: [(行号, 标签)]} 与 {卷标签: 原始行}。

    一册多套（练习题集）与一卷一文件（真题）都归到这里——分组键取标签里
    `·` 前面那段，所以同一文件里出现的 套1/套2 会各成一组。
    """
    idx, raw = {}, {}
    for bank in cfg["banks"]:
        prefix = bank.get("cite_prefix", "")
        for pattern in bank["files"]:
            for path in sorted(glob.glob(os.path.join(root, pattern))):
                name = os.path.basename(path)
                if bank.get("skip_underscore") and name.startswith("_"):
                    continue
                if bank["kind"] == "exam":
                    vol = _vol_of(name, bank)
                    if vol is None:
                        continue
                    mapping = parse_exam(path, prefix + vol, cfg)
                else:
                    mapping = parse_drill(path, prefix, cfg)
                if not mapping:
                    continue
                lines = _read(path)
                for head in dict.fromkeys(lab.split("·", 1)[0] for _ln, lab in mapping):
                    idx[head] = [(ln, lab) for ln, lab in mapping if lab.split("·", 1)[0] == head]
                    raw[head] = lines
    return idx, raw


def _vol_of(name, bank):
    mode = bank.get("vol", "filename")
    if mode == "filename":            # 取文件名前 2 位数字：01xxx.md -> 01
        m = re.match(r"^(\d{1,3})", name)
        return m.group(1).zfill(2) if m else None
    if mode == "filename4":           # 2020-21① -> 03 之类由 files 顺序决定，不用
        return name[:4]
    if mode == "single":              # 整册一个卷号，用 cite_prefix 后的固定值
        return bank.get("vol_value", "1")
    return None


def exist_set(idx, cfg):
    """题库真实存在的题号集合：{卷标签: {"选3", "填4", "三", ...}}"""
    norm = cfg["normalize"]
    exist = {}
    for vol, mapping in idx.items():
        for _ln, lab in mapping:
            if "·" not in lab:
                continue
            head, tail = lab.split("·", 1)
            for k, v in norm.items():
                tail = tail.replace(k, v)
            exist.setdefault(head, set()).add(tail)
    return exist


# ---------------------------------------------------------------- 子命令


def cmd_index(args):
    cfg, idx, _ = _load(args)
    exist = exist_set(idx, cfg)
    total = 0
    for vol in sorted(exist, key=_sort_key):
        items = sorted(exist[vol], key=_sort_key)
        total += len(items)
        print("%s：%d 题  %s" % (vol, len(items), " ".join(items)))
    print("\n合计 %d 题号 / %d 卷册" % (total, len(exist)))
    return 0


def cmd_locate(args):
    cfg, idx, raw = _load(args)
    hits = {}
    for vol, mapping in idx.items():
        lines = raw[vol]
        for lineno, text in enumerate(lines, 1):
            if not re.search(args.keyword, text):
                continue
            if args.only_question and not _is_question_body(text):
                continue
            lab = _label_at(mapping, lineno)
            hits.setdefault((vol, lab), []).append(text.strip()[:110])
    if not hits:
        print("未命中：%s（换关键词，或该知识点在题库中确无对应题）" % args.keyword)
        return 0
    for (vol, lab) in sorted(hits, key=lambda k: (_sort_key(k[0]), _sort_key(k[1]))):
        texts = hits[(vol, lab)]
        print("[%s] %-8s 命中 %d" % (vol, lab, len(texts)))
        for t in texts[:2]:
            print("       %s" % t)
    print("\n共 %d 处（%d 个题号）" % (sum(len(v) for v in hits.values()), len(hits)))
    return 0


def cmd_verify(args):
    cfg, idx, _ = _load(args)
    exist = exist_set(idx, cfg)
    md = open(args.note, encoding="utf-8").read()
    norm = cfg["normalize"]
    total_bad = 0
    for i, pattern in enumerate(cfg["cite_regex"], 1):
        cites = []
        for a, b in re.findall(pattern, md):
            for k, v in norm.items():
                b = b.replace(k, v)
            cites.append("%s·%s" % (a, b))
        uniq = sorted(set(cites))
        bad = [c for c in uniq if c.split("·", 1)[1] not in exist.get(c.split("·", 1)[0], set())]
        print("引用样式 %d：%d 条，去重 %d，无效 %d" % (i, len(cites), len(uniq), len(bad)))
        if bad:
            print("   无效：%s" % " ".join(bad))
        total_bad += len(bad)
    if total_bad:
        _suspect_guard(args.note, cfg, md, total_bad)
    print("\n判定：%s" % ("全部有效" if total_bad == 0 else "存在无效引用"))
    return 0 if total_bad == 0 else 1


def _suspect_guard(note, cfg, md, bad):
    """报量异常先怀疑脚本：大批量无效往往是文档与题库标签不同源，不是文档真错。"""
    if bad < 10:
        return
    print("\n⚠ 无效引用 %d 条，量级异常。按经验这多半是「标签体系不同源」而非文档真错：" % bad)
    print("  ① 先抽 3 条到题库原文核对（人眼确认是假报还是真错）；")
    print("  ② 假报就改本脚本的 normalize / cite_regex，而不是批量改文档；")
    print("  ③ 真错才动文档。改完重跑本命令。")
    print("  参考：%s" % os.path.basename(note))


def _is_question_body(text):
    """题目本体行：`**题目**`、标题行、表格行；解析/延伸段落一律排除。"""
    return bool(re.match(r"^(\*\*题目\*\*|#{2,4}\s|\|\s|^\d+[.、])", text.strip()))


def _label_at(mapping, lineno):
    lab = ""
    for mln, mlabel in mapping:
        if mln <= lineno:
            lab = mlabel
        else:
            break
    return lab


def _sort_key(label):
    """卷号优先、题型次之、题号末位；允许前缀（套1 / 卷1）。"""
    order = {"选": 1, "填": 2, "判": 3, "简": 4, "算": 5, "析": 6, "设": 7}
    m = re.match(r"^[^\d]*(\d+)·([%s]?)(\d*)$" % CN_NUM, label)
    if m:
        return (0, int(m.group(1)), order.get(m.group(2), 9), int(m.group(3) or 0), label)
    m = re.match(r"^[^\d]*(\d+)·([%s])$" % CN_NUM, label)
    if m:
        return (0, int(m.group(1)), 9, _cn2int(m.group(2)), label)
    return (1, 0, 0, 0, label)


def _load(args):
    cfg = load_config(args.config)
    root = os.path.dirname(os.path.abspath(args.config))
    if args.root:
        root = args.root
    idx, raw = build_index(cfg, root)
    if not idx:
        print("错误：配置里的 files 一个也没匹配到（root=%s）" % root, file=sys.stderr)
        sys.exit(2)
    return cfg, idx, raw


def main():
    ap = argparse.ArgumentParser(description="题库题号索引 / 定位 / 引用校验")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index", help="打印题库题号全集")
    p.add_argument("--config", required=True)
    p.add_argument("--root", help="题库根目录（默认取 config 所在目录）")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("locate", help="按关键词定位题号")
    p.add_argument("keyword")
    p.add_argument("--config", required=True)
    p.add_argument("--root")
    p.add_argument("--only-question", action="store_true", help="只保留题目本体行，滤掉解析")
    p.set_defaults(func=cmd_locate)

    p = sub.add_parser("verify", help="校验笔记里题号引用是否真实存在")
    p.add_argument("note")
    p.add_argument("--config", required=True)
    p.add_argument("--root")
    p.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
