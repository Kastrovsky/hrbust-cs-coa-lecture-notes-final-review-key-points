#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_md.py —— 校验整理好的作业 Markdown 是否合格。

两种形态都能校验：
  · 选择题卷（单选/多选）：题号连续、选项字母连续、**答案** 合法且落在选项范围内、
    三件套（答案/解析/知识点）齐全、分节标题的题数与实际一致、易错点汇总足够。
  · 简答题卷：每个大题必须有 **参考答案**，且不得留占位符。

v2（本技能 2026-11-19 起的默认形态）另有五项硬校验，见 SKILL.md「产物铁律」：
  1. 题干 = 原图（每题一张 assets 图；整卷模式允许整卷一张）
  2. 过程图只在 <details> 内
  3. 每题有 **对应章节**（带 md 链接）、**拓展**、**知识总结**
  4. 答案包在 <details><summary>…</summary> 内，且 <summary> 后有空行
  5. 文件头有 `<!-- cx-archive: v2 stem=per-question|whole-paper -->` 声明

用法：
    python check_md.py 作业/05_第5章_章节测试2-1.md
    python check_md.py 作业/                 # 目录则批量校验（跳过 README.md）
    python check_md.py --selftest

退出码：0 全通过；1 有 FAIL（WARN 不影响退出码）。
"""
import argparse
import os
import re
import sys

Q_HEAD = re.compile(r"^###\s*(?:第\s*(\d+)\s*题|(\d+)[\.、])\s*(.*)$")
SECTION = re.compile(r"^##\s+[一二三四五六七八九十]+、(.+?)（(\d+)\s*题")
OPT = re.compile(r"^-\s*([A-H])\.\s*(.+)$")
ANS = re.compile(r"^\*\*答案\*\*[：:]\s*(.+)$")
ANA = re.compile(r"^\*\*(?:解析|错因|分析)[^*（]*")     # **解析**： / **解析（过程）**：
KP = re.compile(r"^\*\*知识点\*\*[：:]")
REF = re.compile(r"^(?:###\s*参考答案|\*\*参考答案\*\*)", re.M)
MY = re.compile(r"^(?:###\s*我的答卷|\*\*我的答卷\*\*)", re.M)
SKIP_SECTION = ("速记", "汇总", "速查", "说明", "附录", "索引", "清单")
LEAD_LETTERS = re.compile(r"^([A-H](?:\s*[、,，]?\s*[A-H])*)")
TODO = ("（待填", "（题干缺失", "待填：", "（图片）")
MIN_PITFALL_ROWS = 4   # 含表头行

# ---- v2 ----
V2_MARK = re.compile(r"<!--\s*cx-archive:\s*v2\b([^>]*)-->")
STEM_MODE = re.compile(r"stem\s*=\s*(per-question|whole-paper)")
Q_HEAD_V2 = re.compile(r"^###\s*(第\s*\d+\s*题|\d+[\.、])")
IMG_REF = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
CHAPTER = re.compile(r"^\*\*对应章节\*\*[：:]", re.M)
EXPAND = re.compile(r"^\*\*拓展\*\*[：:]", re.M)
SUMMARY_BLOCK = re.compile(r"^\*\*知识总结\*\*[：:]", re.M)
MERMAID = re.compile(r"^```\s*(mermaid|flowchart|graph\b)")
DETAILS_OPEN = re.compile(r"<details\b", re.I)
DETAILS_CLOSE = re.compile(r"</details\s*>", re.I)
SUMMARY_TAG = re.compile(r"<summary\b[^>]*>.*?</summary>|<summary\b", re.I)
# 解析正文：从 **解析**（可带"（过程）"等后缀）到下一个 **拓展**/**知识总结**/**知识点**
JIEXI_BLOCK = re.compile(r"\*\*解析[^*]{0,10}\*\*[：:](.*?)(?=\n\*\*(?:拓展|知识总结|知识点)\*\*)", re.S)


def _sections(lines):
    """返回 [(heading, declared_count, lineno)]"""
    out = []
    for i, ln in enumerate(lines):
        m = SECTION.match(ln.strip())
        if m:
            out.append((m.group(1), int(m.group(2)), i))
    return out


def check_choice(lines):
    fail, warn = [], []
    secs = _sections(lines)

    def section_of(lineno):
        cur = None
        for name, declared, i in secs:
            if i < lineno:
                cur = (name, declared)
        return cur

    qs, cur = [], None
    for i, ln in enumerate(lines):
        s = ln.strip()
        m = Q_HEAD.match(s)
        if m:
            _no = int(m.group(1) or m.group(2))
            cur = {"no": _no, "lineno": i, "stem": m.group(3).strip(),
                   "opts": [], "answer": None, "ana": False, "kp": False,
                   "section": section_of(i)}
            qs.append(cur)
            continue
        if cur is None:
            continue
        m = OPT.match(s)
        if m:
            cur["opts"].append(m.group(1))
            continue
        m = ANS.match(s)
        if m:
            cur["answer"] = m.group(1).strip()
            continue
        if ANA.match(s):
            cur["ana"] = True
            continue
        if KP.match(s):
            cur["kp"] = True

    if not qs:
        return None, None

    nos = [q["no"] for q in qs]
    if nos != list(range(1, len(qs) + 1)):
        fail.append("题号不连续：%s" % nos)

    # 分节题数吻合
    for name, declared, idx in secs:
        actual = sum(1 for q in qs if q["section"] and q["section"][0] == name
                     and q["section"][1] == declared)
        if actual != declared:
            fail.append("分节「%s」标题写 %d 题，实际 %d 题" % (name, declared, actual))

    for q in qs:
        tag = "第%d题" % q["no"]
        sec = (q["section"] or ("", 0))[0]
        if not q["opts"]:
            fail.append("%s 没有选项" % tag)
        else:
            exp = [chr(ord("A") + i) for i in range(len(q["opts"]))]
            if q["opts"] != exp:
                fail.append("%s 选项字母应为 %s，实为 %s" % (tag, "".join(exp), "".join(q["opts"])))
        if q["answer"] is None:
            fail.append("%s 缺 **答案**" % tag)
        elif any(t in q["answer"] for t in TODO):
            fail.append("%s 答案是占位符：%r" % (tag, q["answer"]))
        else:
            m = LEAD_LETTERS.match(q["answer"])
            if not m:
                fail.append("%s 答案未以字母开头：%r" % (tag, q["answer"]))
            else:
                letters = re.sub(r"[^A-H]", "", m.group(1))
                if len(set(letters)) != len(letters):
                    fail.append("%s 答案字母重复：%r" % (tag, m.group(1)))
                bad = [c for c in letters if q["opts"] and c not in q["opts"]]
                if bad:
                    fail.append("%s 答案 %s 不在选项范围（选项到 %s）"
                                % (tag, "".join(bad), q["opts"][-1]))
                if "单选" in sec and len(letters) != 1:
                    fail.append("%s 在单选节却有 %d 个答案字母" % (tag, len(letters)))
                if "多选" in sec and len(letters) < 2:
                    warn.append("%s 在多选节只有 1 个字母，确认是否漏选" % tag)
        if not q["ana"]:
            fail.append("%s 缺 **解析**" % tag)
        if not q["kp"]:
            fail.append("%s 缺 **知识点**" % tag)
        if len(q["stem"]) < 4:
            warn.append("%s 题干过短，确认是否丢失" % tag)
    return fail, warn


def check_short(lines, md):
    """简答题卷：按 `## 一、` 大题切分，每大题须有 参考答案。"""
    fail, warn = [], []
    idx = [i for i, ln in enumerate(lines) if re.match(r"^##\s+[一二三四五六七八九十]+、", ln.strip())]
    if not idx:
        return ["既没有 `### N.` 题目，也没有 `## 一、` 大题，无法识别结构"], warn
    idx.append(len(lines))
    for k in range(len(idx) - 1):
        block = "\n".join(lines[idx[k]:idx[k + 1]])
        head = lines[idx[k]].strip().lstrip("# ").strip()
        if any(w in head for w in SKIP_SECTION):
            continue                      # 速记/汇总类小节不当大题校验
        if not REF.search(block):
            fail.append("大题「%s」缺 参考答案" % head[:24])
        if "原题" not in block:
            warn.append("大题「%s」未见 原题 引用" % head[:24])
        if not MY.search(block):
            warn.append("大题「%s」未见 我的答卷，无法做订正对照" % head[:24])
    for t in TODO:
        if t in md:
            fail.append("正文仍含占位符 %r" % t)
    return fail, warn


# ---------------- v2 ----------------

def _v2_blocks(lines):
    """按 `### 第 N 题` / `### N.` 切块，返回 [(start, end)]（end 为下一块的 start 或 `## ` 位置）。"""
    starts = [i for i, ln in enumerate(lines)
              if Q_HEAD_V2.match(ln.strip()) and not ln.strip().startswith("### 参考答案")]
    if not starts:
        return []
    out = []
    for k, s in enumerate(starts):
        nxt = starts[k + 1] if k + 1 < len(starts) else len(lines)
        # 若其间遇到下一个 `## `（分节标题），块在该处结束
        for j in range(s + 1, nxt):
            if lines[j].startswith("## "):
                nxt = j
                break
        out.append((s, nxt))
    return out


def check_v2(lines, md):
    """返回 (fail, warn, applied)。applied=False 表示文件未声明 v2。"""
    m = V2_MARK.search(md)
    if not m:
        return [], [], False
    sm = STEM_MODE.search(m.group(1))
    mode = sm.group(1) if sm else "per-question"
    fail, warn = [], []

    blocks = _v2_blocks(lines)
    if not blocks:
        fail.append("v2 形态下未找到任何 `### 第 N 题` 题块")
        return fail, warn, True

    # 1) 图片：per-question 每题一张；whole-paper 整份至少一张
    total_imgs = len(IMG_REF.findall(md))
    if total_imgs == 0:
        fail.append("全文没有任何图片引用——题干必须是作业原图")
    if mode == "whole-paper" and total_imgs < 1:
        fail.append("whole-paper 模式至少需要一张整卷题干图")
    bad_img = [p for p in IMG_REF.findall(md) if not p.startswith(("assets/", "./assets/"))]
    if bad_img:
        fail.append("图片未放在 assets/ 下：%s" % bad_img[:3])

    # 2/3/4) 逐题检查
    for s, e in blocks:
        title = lines[s].strip().lstrip("# ").strip()
        tag = title[:26]
        seg = lines[s:e]
        body = "\n".join(seg)

        if mode == "per-question" and not IMG_REF.search(body):
            fail.append("「%s」缺题干原图（per-question 模式每题一张 assets 图）" % tag)
        if not DETAILS_OPEN.search(body):
            fail.append("「%s」缺 <details> 折叠" % tag)
        elif not DETAILS_CLOSE.search(body):
            fail.append("「%s」<details> 未闭合" % tag)
        if not CHAPTER.search(body):
            fail.append("「%s」缺 **对应章节**" % tag)
        else:
            # 对应章节行必须带 md 链接
            for ln in seg:
                if CHAPTER.match(ln.strip()):
                    if "](" not in ln or ".md" not in ln:
                        fail.append("「%s」**对应章节** 没有 md 链接：%s" % (tag, ln.strip()[:60]))
                    break
        if not EXPAND.search(body):
            fail.append("「%s」缺 **拓展**" % tag)
        if not SUMMARY_BLOCK.search(body):
            fail.append("「%s」缺 **知识总结**" % tag)

        # 解析内容不得在引导句后断掉：v2 重排最常见的隐性回归是"列表/表格被整段吃掉"，
        # 只剩一句"……如下："再接结论句，结构与四件套全齐但内容空了一截。
        jm = JIEXI_BLOCK.search(body)
        if jm:
            jbody = jm.group(1)
            if jbody.rstrip().endswith(("：", ":")):
                fail.append("「%s」解析以冒号结尾——后面的分点列表/表格被截断了" % tag)
            elif "\n\n\n" in jbody:
                warn.append("「%s」解析内有连续空行，疑有表格/列表被删，请对照旧版" % tag)
            elif len(re.sub(r"\s+", "", jbody)) < 12:
                warn.append("「%s」解析过短（不足 12 字），可能是引导句留下了、正文丢了" % tag)

        # <summary> 后必须空行（CommonMark 规则，否则块内 markdown 不渲染）
        for i, ln in enumerate(seg):
            if SUMMARY_TAG.search(ln) and "</summary>" in ln:
                if i + 1 < len(seg) and seg[i + 1].strip() != "":
                    fail.append("「%s」<summary> 后缺空行，块内 markdown 将不渲染" % tag)
                break

    # 2) 过程图只能在 <details> 内
    depth = 0
    for i, ln in enumerate(lines):
        if DETAILS_OPEN.search(ln):
            depth += 1
        if MERMAID.match(ln.strip()) and depth == 0:
            fail.append("第 %d 行：流程图出现在 <details> 之外，题干区不得用过程图替代原图" % (i + 1))
        if DETAILS_CLOSE.search(ln) and depth > 0:
            depth -= 1

    return fail, warn, True


def check(path):
    md = open(path, encoding="utf-8").read()
    lines = md.split("\n")

    f2, w2, applied = check_v2(lines, md)
    if applied:
        fail, warn = list(f2), list(w2)
        # 只有确属选择题卷（出现 `- A.` 选项）才跑答案合法性；简答卷不适用
        if re.search(r"^-\s*A\.\s", md, re.M):
            fc, wc = check_choice(lines)
            if fc is not None:
                fail += fc
                warn += wc
        # v2 是逐题折叠体例，不套简答卷的「每大题必含参考答案」规则
    else:
        fail, warn = check_choice(lines)
        if fail is None:                   # 选择题形态没识别到 → 当简答题卷
            fail, warn = check_short(lines, md)
        fail = ["未声明 `<!-- cx-archive: v2 stem=… -->`，按旧骨架计（缺原图/折叠/章节链接）"] + list(fail)

    rows = 0
    in_pit = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            in_pit = "易错点" in s
            continue
        if in_pit and s.startswith("|") and "---" not in s:
            rows += 1
    if any("易错点" in ln for ln in lines) and rows < MIN_PITFALL_ROWS:
        warn.append("易错点汇总只有 %d 行（含表头），建议补足 %d 条以上"
                    % (rows, MIN_PITFALL_ROWS - 1))
    return fail, warn


SELFTEST_GOOD = """<!-- cx-archive: v2 stem=per-question -->
# 测试卷

## 一、单选题（1 题，每题 1 分）

### 1. 下列哪个是块设备

![第1题原图](assets/ch05_q01.png)

- A. 磁盘
- B. 键盘

<details>
<summary>展开答案与解析</summary>

**答案**：A

**解析（过程）**：磁盘按块传送。

**知识点**：设备分类。

**拓展**：块设备与字符设备的分界。

**知识总结**：按数据单位分块/字符两类。

**对应章节**：[第5章 · 5.2 I/O 设备](../第5章_输入输出系统/5.2_I_O设备与接口_IODeviceInterface.md)

</details>

## 二、多选题（1 题，每题 2 分）

### 第 2 题

![第2题原图](assets/ch05_q02.png)

- A. DRAM
- B. SRAM
- C. 磁盘

<details>
<summary>展开答案与解析</summary>

**答案**：A、B（本人作答：ABC ✔）

**解析**：磁盘是直接存取。

**知识点**：存取方式分类。

**拓展**：随机存取与直接存取的区别。

**知识总结**：RAM 两类都随机存取。

**对应章节**：[第4章 · 4.1 存储器概述](../第4章_存储器/4.1_存储器概述_MemoryOverview.md)

</details>

## 易错点汇总

| 易错点 | 正确结论 |
|---|---|
| a | b |
| c | d |
| e | f |
"""

SELFTEST_BAD = (SELFTEST_GOOD
                .replace("**答案**：A", "**答案**：（待填）")
                .replace("**知识总结**：按数据单位分块/字符两类。", "")
                .replace("- B. 键盘", "- C. 键盘")
                .replace("**对应章节**：[第5章 · 5.2 I/O 设备](../第5章_输入输出系统/5.2_I/O设备与接口_IODeviceInterface.md)", "**对应章节**：第5章")
                .replace("![第2题原图](assets/ch05_q02.png)", "```mermaid\ngraph TD\nA-->B\n```")
                .replace("<summary>展开答案与解析</summary>\n\n**答案**：A、B", "<summary>展开答案与解析</summary>\n**答案**：A、B"))

SELFTEST_LEGACY = """# 旧骨架

## 一、单选题（1 题，每题 1 分）

### 1. 下列哪个是块设备

- A. 磁盘
- B. 键盘

**答案**：A

**解析**：磁盘按块传送。

**知识点**：设备分类。
"""

SELFTEST_WHOLE = """<!-- cx-archive: v2 stem=whole-paper -->
# 整卷模式

## 一、原题

![整卷题干原图](assets/ch01_paper.png)

## 二、逐题解析

### 第 1 题

<details>
<summary>展开答案与解析</summary>

**答案**：见解析

**解析**：略。

**拓展**：略。

**知识总结**：略。

**对应章节**：[第1章 · 1.1 抽象数据类型](../第1章_绪论/1.1_抽象数据类型举例_三元组Triplet.md)

</details>
"""


def selftest():
    import tempfile
    # 解析被截断：引导句还在、后面的分点列表没了 —— v2 重排最典型的隐性回归
    trunc = SELFTEST_GOOD.replace("**解析**：磁盘是直接存取。",
                                  "**解析**：磁盘是直接存取，理由如下：")
    assert trunc != SELFTEST_GOOD, "自检样例替换失败，检查 SELFTEST_GOOD 文本"
    cases = [("v2-choice-good", SELFTEST_GOOD, 0),
             ("v2-choice-bad", SELFTEST_BAD, 1),
             ("legacy-no-mark", SELFTEST_LEGACY, 1),
             ("v2-whole-paper", SELFTEST_WHOLE, 0),
             ("v2-jiexi-truncated", trunc, 1)]
    bad = 0
    for name, text, want in cases:
        fd, p = tempfile.mkstemp(suffix=".md", text=True)
        os.close(fd)
        open(p, "w", encoding="utf-8").write(text)
        f, w = check(p)
        os.unlink(p)
        ok = (len(f) > 0) == bool(want)
        print(("PASS" if ok else "FAIL") + "  case-%s  fail=%d warn=%d" % (name, len(f), len(w)))
        if not ok:
            bad += 1
            print("      ", f)
    print("自检：%d 例，FAIL %d" % (len(cases), bad))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description="校验作业 Markdown 的原图/折叠/章节链接/三件套")
    ap.add_argument("target", nargs="?", help="md 文件或目录")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.target:
        ap.error("需要 md 路径或目录，或用 --selftest")

    files = []
    if os.path.isdir(a.target):
        files = [os.path.join(a.target, fn) for fn in sorted(os.listdir(a.target))
                 if fn.endswith(".md") and fn != "README.md"]
    else:
        files = [a.target]

    total = 0
    for p in files:
        f, w = check(p)
        total += len(f)
        print("%s  %s" % ("FAIL" if f else "PASS", os.path.basename(p)))
        for x in f:
            print("   ✗ %s" % x)
        for x in w:
            print("   ! %s" % x)
    print("----\n共 %d 个文件，FAIL 项 %d" % (len(files), total))
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
