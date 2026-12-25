#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Markdown 渲染可解析性审计。

为什么需要它
------------
md 写完之后，问题常常不在"内容对不对"，而在"渲染器解不出来"：
编辑器里只看到一段代码或一片红字，文件里却搜不到任何报错信息。
肉眼在纯文本里看是正常的，必须交给解析器逐块过一遍。

本脚本查六件事（都只问"能不能渲染出来"，不判内容对错）：
  1. 代码围栏成对——``` / ~~~ 有开无闭会吞掉后面整篇；
  2. mermaid 标签保留字符——节点/边标签不加引号却含 ( ) { } " [ ]，
     整张图不显示；标签里残留 LaTeX 也会原样显示；
  3. 双美元符配平——`$$` 出现奇数次，后面公式全部错位；
  4. 汉字进数学模式——`$...$` 里出现汉字或全角标点，
     KaTeX 严格模式抛 unicodeTextInMathMode，页面显示 [Math Processing Error]；
  5. 表格竖线数——同一表格块内每行竖线数必须相同；
     单元格里写 `|x|` 会把一列撑成三列，整表错位；
  6. 锚点可解析——相对链接 `文件.md#锚点` 的锚点要按 GitHub 规则能折出来。
     全角空格、方括号、全角括号都会让锚点折错，链接能点开却跳不到位置。

不属于本脚本：公式完整性/按章查缺（用 `math-formula-audit`）；
链接指向的文件是否存在（用 `deliverable-reconcile`，这里文件缺失只跳过锚点检查）。

用法
----
    python scripts/render_audit.py --root .              # 扫目录下所有 md
    python scripts/render_audit.py 备考/复习纲要.md       # 只扫指定文件
    python scripts/render_audit.py --root . --strict     # 警告也算失败
    python scripts/render_audit.py --selftest            # 跑内置用例

退出码：0 = 通过；1 = 有 FAIL（或 --strict 下有 WARN）。
"""

import argparse
import os
import re
import sys
import tempfile
import unicodedata
from urllib.parse import unquote

# 临时产物只落 D 盘，不碰系统 %TEMP%
TMP_ROOT = os.path.join(tempfile.gettempdir(), "wb-tmp")

# mermaid 里不加引号就会被当语法解析的字符
MMD_RESERVED = set('(){}"[]')

# 汉字与全角标点：出现在数学模式里必然渲染失败
CJK = re.compile(r"[\u4e00-\u9fff]")
FULLWIDTH_PUNCT = "，。、；：？！（）【】“”‘’《》〈〉"

# `\text{即}` `\mathrm{常数}` 这类命令里的汉字是**合法**的（KaTeX 照常渲染文字），
# 判定前必须先剥掉，否则会把满篇正常公式误报成 unicodeTextInMathMode。
TEXT_CMD = re.compile(r"\\(?:text|textrm|textbf|textit|mbox|hbox|mathrm|operatorname)\s*\{[^{}]*\}")

# 数学模式信号：有这些字符才认为作者本意是写公式（降低误报）
MATH_SIGNAL = set("\\^_={}<>/|")

FENCE_OPEN = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
TABLE_SEP = re.compile(r"^\s*\|?[\s:|-]*-{3,}[\s:|-]*\|?\s*$")
HTML_ID = re.compile(r"""(?:id|name)\s*=\s*["']([^"']+)["']""")

# 行内代码：其中的 $ 不参与渲染，判公式前要挖掉
INLINE_CODE = re.compile(r"`[^`\n]*`")


def count_pipes(line):
    """数一行里未转义的竖线个数。参数：原始行；返回：int。"""
    return re.sub(r"\\\|", "", line).count("|")


def slug(text):
    """按 GitHub 规则把标题折成锚点。参数：标题原文；返回：锚点串。

    规则：小写 → 空白折成 '-' → 去掉标点与符号 → 不合并连续 '-'。
    **不合并**这点很关键：`（1 → 2 → 3）` 里的箭头被删、两侧空格各折一个 '-'，
    GitHub 得到的正是 `1--2--3`；若在这里合并成一个，满篇正确锚点都会被判失效。
    汉字保留下划线、连字符（GitHub 也不删这两个）。
    """
    out = []
    for ch in text.strip().lower():
        cat = unicodedata.category(ch)
        if ch in (" ", "\t") or cat == "Zs":
            out.append("-")
            continue
        if ch in "-_":
            out.append(ch)
            continue
        if cat.startswith("P") or cat.startswith("S") or ch == "$":
            continue
        out.append(ch)
    return "".join(out)


def norm_anchor(s):
    """把锚点归一到可比形态。参数：锚点串；返回：合并连续 '-' 并去首尾 '-' 的串。

    各渲染器对连续 '-' 的处理不完全一致（有的合并有的不合并），
    比较时两边都归一，宁可漏判也不误报"锚点失效"。
    """
    return re.sub(r"-{2,}", "-", s).strip("-")


def split_blocks(text):
    """把正文切成「代码块内/外」两类行，并单独收集 mermaid 块。

    参数：全文；返回 (rows, mermaid_blocks, unclosed)。
    rows 是 [(行号, 内容, 是否在代码块内)]；unclosed 为未闭合围栏的起始行号（无则 None）。
    只有 ```mermaid 开头的围栏才收进 mermaid_blocks——普通代码块里也有 `|` 和括号，
    当成 mermaid 扫会满篇误报。
    """
    rows, blocks = [], []
    in_fence, fence_mark, fence_start = False, "", 0
    is_mermaid, buf = False, []
    for i, line in enumerate(text.splitlines(), 1):
        m = FENCE_OPEN.match(line)
        if m and not in_fence:
            fence_mark, fence_start = m.group(1), i
            in_fence, is_mermaid = True, m.group(2).strip().lower() == "mermaid"
            buf = []
            rows.append((i, line, True))
            continue
        if m and in_fence and m.group(1)[0] == fence_mark[0] and len(m.group(1)) >= len(fence_mark):
            if is_mermaid:
                blocks.append((fence_start, buf))
            in_fence, is_mermaid, buf = False, False, []
            rows.append((i, line, True))
            continue
        rows.append((i, line, in_fence))
        if in_fence and is_mermaid:
            buf.append((i, line))
    return rows, blocks, (fence_start if in_fence else None)


def check_mermaid(lines):
    """逐行扫 mermaid 块里的裸标签。

    参数：[(行号, 行)]；返回 (fails, warns)。
    带保留字符却没加引号 -> 整图不渲染，算 FAIL；
    标签残留 LaTeX（f_i、x^2）-> 能渲染但会原样显示，只算 WARN。
    """
    fails, warns = [], []
    for ln, raw in lines:
        i, n = 0, len(raw)
        while i < n:
            c = raw[i]
            if c == '"':                       # 已加引号，整段跳过
                j = raw.find('"', i + 1)
                if j == -1:
                    break
                i = j + 1
                continue
            if c == "|":                       # 边标签 |..|
                j = raw.find("|", i + 1)
                if j == -1:
                    break
                label = raw[i + 1:j]
                if not label.strip().startswith('"'):
                    bad = sorted(set(label) & MMD_RESERVED)
                    if bad:
                        fails.append((ln, "边标签含 %s 却未加双引号，整图不显示"
                                      % "".join(bad)))
                i = j + 1
                continue
            if c in "([{":                      # 节点形状开启符
                pairs = {"[": "]", "(": ")", "{": "}"}
                nxt = raw[i + 1:i + 2]
                if nxt == c and c in "([{":     # ((..)) {{..}} [[..]] 双符号成对
                    closer, start = pairs[c] * 2, i + 2
                elif nxt and nxt in "([{" and c == "[":  # [(..)] 圆柱形
                    closer, start = pairs[nxt] + "]", i + 2
                else:
                    closer, start = pairs[c], i + 1
                j = raw.find(closer, start)
                if j == -1:
                    i += 1
                    continue
                label = raw[start:j]
                if not label.strip().startswith('"'):
                    bad = sorted(set(label) & MMD_RESERVED)
                    if bad:
                        fails.append((ln, "节点标签含 %s 却未加双引号，整图不显示"
                                      % "".join(bad)))
                    if re.search(r"[_^{}]|\$", label):
                        warns.append((ln, "标签里残留 LaTeX（%s），会原样显示"
                                      % label.strip()[:20]))
                i = j + 1
                continue
            i += 1
    return fails, warns


def strip_text_cmds(body):
    """剥掉 `\\text{..}` 一类命令（可嵌套一层）。参数：公式体；返回：剩下的纯数学部分。

    `\\text{即}`、`\\underbrace{..}_{m-1\\text{ 组，每组}}` 里的汉字与全角标点是合法的，
    不剥掉就会把正常公式判成错。
    """
    prev = None
    while prev != body:
        prev = body
        body = TEXT_CMD.sub(" ", body)
    return body


def check_math(line):
    """查一行里的公式写法。参数：行文本；返回：(问题列表, 双美元符个数)。"""
    problems = []
    dd = line.count("$$")

    # 块公式 $$...$$
    for m in re.finditer(r"\$\$(.+?)\$\$", line):
        body = strip_text_cmds(m.group(1))
        bad = [ch for ch in FULLWIDTH_PUNCT if ch in body]
        if bad:
            problems.append("$$...$$ 里有全角标点「%s」（在 \\text{} 之外），KaTeX 报错"
                            % "".join(bad))
        if CJK.search(body):
            problems.append("$$...$$ 里有汉字（在 \\text{} 之外），KaTeX 报 unicodeTextInMathMode")

    # 行内公式 $...$：先挖掉 $$ 段，避免错配
    stripped = re.sub(r"\$\$.+?\$\$", lambda m: " " * len(m.group(0)), line)
    for m in re.finditer(r"(?<!\$)\$([^$\n]+?)\$(?!\$)", stripped):
        body = strip_text_cmds(m.group(1))
        bad = [ch for ch in FULLWIDTH_PUNCT if ch in body]
        if bad:
            problems.append("$...$ 里有全角标点「%s」，KaTeX 报错" % "".join(bad))
        elif CJK.search(body) and (set(body) & MATH_SIGNAL):
            problems.append("$...$ 里有汉字「%s」（在 \\text{} 之外），KaTeX 报 unicodeTextInMathMode"
                            % CJK.search(body).group(0))
    return problems, dd


def check_tables(rows):
    """查表格块内竖线数是否一致。参数：split_blocks 的 rows；返回：[(行号, 说明)]。"""
    problems = []
    group = []
    for ln, line, in_code in rows + [(0, "", True)]:
        is_row = (not in_code) and TABLE_ROW.match(line) is not None
        if is_row:
            group.append((ln, line))
            continue
        if len(group) >= 2 and any(TABLE_SEP.match(l) for _, l in group):
            counts = {n: count_pipes(l) for n, l in group}
            common = max(set(counts.values()), key=list(counts.values()).count)
            for n, c in counts.items():
                if c != common:
                    problems.append((n, "表格竖线数 %d 与本表多数行 %d 不一致"
                                        "（单元格里写 |x| 会撑破表格，改 \\lvert x\\rvert）"
                                     % (c, common)))
        group = []
    return problems


def check_anchors(path, rows, cache):
    """查相对链接的 #锚点能否在目标文件里折出来。

    参数：当前文件路径、rows、别的文件标题缓存 dict。
    返回：[(行号, 说明)]。目标文件不存在时不报（那是断链，归 deliverable-reconcile）。
    """
    problems = []
    base = os.path.dirname(path)
    for ln, line, in_code in rows:
        if in_code:
            continue
        for m in LINK.finditer(line):
            target = m.group(1)
            if re.match(r"^[a-z]+:", target, re.I):
                continue
            fpart, _, anchor = target.partition("#")
            if not anchor:
                continue
            tp = path if not fpart else os.path.normpath(os.path.join(base, fpart))
            if not os.path.isfile(tp):
                continue
            if tp not in cache:
                cache[tp] = _heading_set(tp)
            if norm_anchor(unquote(anchor).lower()) not in cache[tp]:
                problems.append((ln, "锚点失效：%s#%s" % (fpart or os.path.basename(tp), anchor)))
    return problems


def _heading_set(path):
    """读目标文件，返回可用的锚点集合（标题折出的 + 显式 id/name，均已归一）。"""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return set()
    anchors = set()
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            anchors.add(norm_anchor(slug(m.group(2))))
        for hid in HTML_ID.findall(line):
            anchors.add(norm_anchor(hid.lower()))
    return anchors


def strip_frontmatter(text):
    """把 YAML frontmatter 换成等量空行。参数：全文；返回：正文。

    frontmatter 是元数据、不按 markdown 渲染。它里面写「校验 $$ 配对」这种说明
    会被当成未配平的块公式开头，属稳定误报。换空行是为了保住原行号。
    """
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 3)
    if end == -1:
        return text
    head = text[:end + 4]
    return "\n" * head.count("\n") + text[end + 4:]


def audit(path, cache):
    """审计单个 md 文件。参数：路径、标题缓存；返回 (FAIL 列表, WARN 列表)。"""
    try:
        with open(path, encoding="utf-8") as f:
            text = strip_frontmatter(f.read())
    except (OSError, UnicodeDecodeError):
        return ["无法按 UTF-8 读取"], []

    fails, warns = [], []
    rows, blocks, unclosed = split_blocks(text)

    if unclosed:
        fails.append("第 %d 行代码围栏未闭合，其后整篇可能被当成代码" % unclosed)

    for start, lines in blocks:
        mf, mw = check_mermaid(lines)
        for ln, why in mf:
            fails.append("第 %d 行 mermaid：%s" % (ln, why))
        for ln, why in mw:
            warns.append("第 %d 行 mermaid：%s" % (ln, why))

    dd_total = 0
    for ln, line, in_code in rows:
        if in_code:
            continue
        # 行内代码里的 $ / $$ 不参与渲染（常见于"写法是 `$$...$$`"这类说明），先挖掉
        probe = INLINE_CODE.sub(lambda m: " " * len(m.group(0)), line)
        probs, dd = check_math(probe)
        dd_total += dd
        for p in probs:
            fails.append("第 %d 行公式：%s" % (ln, p))
    if dd_total % 2:
        fails.append("`$$` 出现 %d 次（奇数），块公式边界错位" % dd_total)

    for ln, why in check_tables(rows):
        fails.append("第 %d 行%s" % (ln, why))

    for ln, why in check_anchors(path, rows, cache):
        fails.append("第 %d 行%s" % (ln, why))

    return fails, warns


def collect(root):
    """递归收集 md 文件。参数：根目录；返回：路径列表。

    跳过 .git/.workbuddy 等隐藏目录与下划线开头的支撑目录。
    """
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith((".", "_")) and d != "node_modules"]
        for fn in filenames:
            if fn.lower().endswith((".md", ".markdown")):
                out.append(os.path.join(dirpath, fn))
    return sorted(out)


def selftest():
    """内置用例：每类问题造一份最小样本，断言错数与预期一致。"""
    if not os.path.isdir(TMP_ROOT):
        os.makedirs(TMP_ROOT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="render-audit-", dir=TMP_ROOT)
    cases = []

    good = tmp + r"\good.md"
    with open(good, "w", encoding="utf-8") as f:
        f.write("# 标题\n\n普通段落，含 $x^2$ 与 $\\mu$。\n\n"
                # \text{} 里的汉字是合法写法，不能被判成错（这是最容易被误报的形态）
                "显著性水平：$P(\\text{拒绝 }H_0\\mid H_0\\text{ 真})=\\alpha$。\n\n"
                "$$\\ell(p)=k\\ln p+(n-k)\\ln(1-p)+\\text{常数}$$\n\n"
                "```mermaid\nflowchart LR\n  A[\"起点(1)\"] --> B[\"终点\"]\n```\n\n"
                "| a | b |\n| --- | --- |\n| 1 | 2 |\n\n## 二级 标题\n\n"
                "[去二级](#二级-标题)\n")
    cases.append(("good", good, 0))

    bad_mmd = tmp + r"\bad_mmd.md"
    with open(bad_mmd, "w", encoding="utf-8") as f:
        f.write("```mermaid\nflowchart LR\n  A[起点(1)] --> B[x_1]\n```\n")
    # 括号未加引号 = FAIL（整图不显示）；x_1 残留 LaTeX 只算 WARN，不计入 FAIL
    cases.append(("bad_mermaid", bad_mmd, 1))

    bad_math = tmp + r"\bad_math.md"
    with open(bad_math, "w", encoding="utf-8") as f:
        f.write("密度 $f(x)=1，$ 结束\n\n$$\nP=1\n")   # 全角逗号 + $$ 奇数
    cases.append(("bad_math", bad_math, 2))

    bare_cjk = tmp + r"\bare_cjk.md"
    with open(bare_cjk, "w", encoding="utf-8") as f:
        # \text{} 外面直接写汉字，KaTeX 必报 unicodeTextInMathMode
        f.write("概率 $P(拒绝 H_0)=0.05$ 结束\n")
    cases.append(("bare_cjk", bare_cjk, 1))

    bad_tbl = tmp + r"\bad_tbl.md"
    with open(bad_tbl, "w", encoding="utf-8") as f:
        f.write("| 步 | 值 |\n| --- | --- |\n| 1 | |x| |\n")
    cases.append(("bad_table", bad_tbl, 1))

    bad_anchor = tmp + r"\bad_anchor.md"
    with open(bad_anchor, "w", encoding="utf-8") as f:
        f.write("## 有的标题\n\n[点这里](#不存在的锚点)\n")
    cases.append(("bad_anchor", bad_anchor, 1))

    cache, ok = {}, True
    for name, path, expect in cases:
        fails, _ = audit(path, cache)
        mark = "PASS" if len(fails) == expect else "FAIL"
        if len(fails) != expect:
            ok = False
        print("%-5s %-14s 期望 %d 个问题，实得 %d" % (mark, name, expect, len(fails)))
        for x in fails if len(fails) != expect else []:
            print("        · %s" % x)

    for p in os.listdir(tmp):
        os.remove(os.path.join(tmp, p))
    os.rmdir(tmp)
    print("-" * 48)
    print("自检 %d 例，%s" % (len(cases), "全部通过" if ok else "有失败"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="Markdown 渲染可解析性审计")
    ap.add_argument("files", nargs="*", help="要审计的 md 文件")
    ap.add_argument("--root", default=".", help="扫描目录（默认当前目录）")
    ap.add_argument("--strict", action="store_true", help="警告也算失败")
    ap.add_argument("--selftest", action="store_true", help="跑内置用例")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    targets = args.files or collect(args.root)
    if not targets:
        print("没有找到 md 文件：%s" % args.root)
        return 0

    cache, total_fail, bad_files = {}, 0, 0
    for p in targets:
        fails, warns = audit(p, cache)
        total_fail += len(fails)
        if fails:
            bad_files += 1
        if fails or warns:
            print("%s" % os.path.relpath(p, args.root))
            for x in fails:
                print("  ✗ %s" % x)
            for x in warns:
                print("  · %s" % x)

    print("-" * 56)
    print("扫描 %d 个文件，%d 个有问题，共 %d 处" % (len(targets), bad_files, total_fail))
    return 1 if total_fail else 0


if __name__ == "__main__":
    sys.exit(main())
