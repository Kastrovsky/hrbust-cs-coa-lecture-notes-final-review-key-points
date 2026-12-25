# -*- coding: utf-8 -*-
"""
公式完整性审计脚本（math-formula-audit）

作用
----
扫描课程项目下的章节目录（第N章_xxx）与公式大全文件，按 CHAPTER_ANCHORS 里的
"必备公式条目"逐条做关键词比对，输出每章的缺失清单；同时检查 Markdown 的
$$ 配对与代码围栏是否成对。

用法
----
    python audit_formulas.py --root "D:/文件/大二/随机数学"
    python audit_formulas.py --root . --only 3 --no-write

参数
----
--root     课程项目根目录
--report   报告输出路径（默认 <root>/学习资料/公式完整性审计报告.md）
--no-write 只打印不写文件
--only     只审计指定章号，逗号分隔，如 3 或 3,4

说明
----
脚本只读源文件、只写报告，不修改任何课程资料。
"""

import argparse
import datetime
import os
import re
import sys

# ---------------------------------------------------------------------------
# 每章"必备公式条目"清单：{章号: [(条目名, [关键词同义词...]), ...]}
# 命中任一关键词即判定该条目"已覆盖"，以容忍不同写法。
# ---------------------------------------------------------------------------
CHAPTER_ANCHORS = {
    1: [
        ("德摩根律", ["德摩根", "对偶律", "overline{A\\cup B}"]),
        ("古典概型", ["古典概型"]),
        ("几何概型", ["几何概型"]),
        ("加法公式", ["加法公式"]),
        ("减法公式", ["减法公式", "减法"]),
        ("对立事件", ["对立事件", "对立公式"]),
        ("条件概率", ["条件概率"]),
        ("乘法公式", ["乘法公式"]),
        ("全概率公式", ["全概率"]),
        ("贝叶斯公式", ["贝叶斯"]),
        ("独立性", ["相互独立", "独立性"]),
        ("伯努利概型", ["伯努利", "二项概率"]),
    ],
    2: [
        ("分布函数", ["分布函数"]),
        ("分布律", ["分布律"]),
        ("概率密度", ["概率密度"]),
        ("0-1 分布", ["0-1 分布", "0-1分布", "两点分布"]),
        ("二项分布", ["二项分布"]),
        ("泊松分布", ["泊松"]),
        ("几何分布", ["几何分布"]),
        ("均匀分布", ["均匀分布"]),
        ("指数分布", ["指数分布"]),
        ("正态分布", ["正态分布", "正态"]),
        ("标准化", ["标准化"]),
        ("随机变量函数的分布", ["函数的分布", "函数分布"]),
    ],
    3: [
        ("联合分布函数", ["联合分布函数", "F(x,y)"]),
        ("联合分布律", ["联合分布律", "联合分布"]),
        ("联合概率密度", ["联合概率密度", "联合密度"]),
        ("边缘分布", ["边缘分布", "边缘密度"]),
        ("条件分布", ["条件分布", "条件密度"]),
        ("独立性判据", ["独立性", "相互独立"]),
        ("卷积公式", ["卷积"]),
        ("正态可加性", ["可加性", "正态可加"]),
        ("极值分布", ["最大值", "最小值", "极值分布"]),
        ("二维均匀分布", ["二维均匀", "区域上服从均匀"]),
        ("二维正态分布", ["二维正态"]),
        ("商的分布", ["商的分布", "Z=X/Y", "X/Y"]),
        ("积的分布", ["积的分布", "Z=XY"]),
    ],
    4: [
        ("数学期望", ["数学期望", "期望"]),
        ("期望的性质", ["E(aX", "E(X+Y)", "期望的性质"]),
        ("方差", ["方差"]),
        ("方差的性质", ["D(aX", "D(X+Y)", "方差的性质"]),
        ("协方差", ["协方差"]),
        ("相关系数", ["相关系数"]),
        ("矩", ["原点矩", "中心矩"]),
        ("协方差矩阵", ["协方差矩阵"]),
    ],
    5: [
        ("切比雪夫不等式", ["切比雪夫不等式"]),
        ("切比雪夫大数定律", ["切比雪夫大数", "切比雪夫定理"]),
        ("伯努利大数定律", ["伯努利大数"]),
        ("辛钦大数定律", ["辛钦"]),
        ("中心极限定理", ["中心极限"]),
        ("棣莫弗-拉普拉斯定理", ["棣莫弗", "拉普拉斯"]),
        ("依概率收敛", ["依概率收敛"]),
    ],
    6: [
        ("统计量", ["统计量"]),
        ("样本均值", ["样本均值"]),
        ("样本方差", ["样本方差"]),
        ("卡方分布", ["卡方分布", "chi^2", "χ^2", "$\\chi^2$ 分布", "\\chi^2(n)"]),
        ("t 分布", ["t 分布", "t分布", "$t$ 分布", "t(n)"]),
        ("F 分布", ["F 分布", "F分布", "$F$ 分布", "F(n_1"]),
        ("抽样分布定理", ["抽样分布", "抽样定理"]),
    ],
    7: [
        ("矩估计", ["矩估计"]),
        ("最大似然估计", ["最大似然", "极大似然"]),
        ("无偏性", ["无偏"]),
        ("有效性", ["有效性", "更有效"]),
        ("一致性", ["一致性", "相合"]),
        ("区间估计", ["区间估计", "置信区间"]),
    ],
    8: [
        ("原假设与备择假设", ["原假设", "备择假设"]),
        ("两类错误", ["两类错误", "弃真", "取伪"]),
        ("Z 检验", ["Z 检验", "Z检验"]),
        ("t 检验", ["t 检验", "t检验"]),
        ("卡方检验", ["卡方检验", "χ² 检验", "χ^2 检验", "\\chi^2$ 检验", "\\chi^2 检验"]),
        ("F 检验", ["F 检验", "F检验"]),
        ("拟合优度检验", ["拟合优度", "拟合检验"]),
    ],
}


def read_text(path):
    """读 UTF-8 文本，失败则用 GBK 兜底。"""
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


def find_chapter_dirs(root):
    """找形如 第N章_xxx 的目录，返回 {章号: 绝对路径}。"""
    result = {}
    for name in sorted(os.listdir(root)):
        m = re.match(r"^第\s*(\d+)\s*章", name)
        full = os.path.join(root, name)
        if m and os.path.isdir(full):
            result[int(m.group(1))] = full
    return result


def collect_markdown(directory):
    """递归收集目录内所有 .md，拼成一段文本。"""
    chunks = []
    for dirpath, _dirnames, filenames in os.walk(directory):
        for fn in sorted(filenames):
            if fn.lower().endswith(".md"):
                chunks.append(read_text(os.path.join(dirpath, fn)))
    return "\n".join(chunks)


def check_anchors(text, anchors):
    """返回缺失条目名列表。"""
    missing = []
    for label, keywords in anchors:
        if not any(k in text for k in keywords):
            missing.append(label)
    return missing


def format_issues(text):
    """检查 $$ 与代码围栏是否成对。"""
    issues = []
    if text.count("$$") % 2 != 0:
        issues.append("`$$` 数量为奇数，存在未闭合的独立公式")
    if text.count("```") % 2 != 0:
        issues.append("代码围栏 ``` 数量为奇数，存在未闭合代码块")
    return issues


def split_formula_book(text):
    """按 '### 第 N 章' 切分公式大全，返回 {章号: 该章正文}。"""
    sections = {}
    parts = re.split(r"(?m)^###\s*第\s*(\d+)\s*章[^\n]*$", text)
    for i in range(1, len(parts), 2):
        try:
            no = int(parts[i])
        except ValueError:
            continue
        sections[no] = parts[i + 1] if i + 1 < len(parts) else ""
    return sections


def locate_formula_book(root):
    """在 学习资料/ 下定位公式大全，优先"思维导图"，排除审计报告自身。"""
    base = os.path.join(root, "学习资料")
    search_dirs = [base] if os.path.isdir(base) else [root]
    candidates = []
    for d in search_dirs:
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith(".md"):
                continue
            if "报告" in fn or "审计" in fn:
                continue
            if "思维导图" in fn:
                candidates.append((0, os.path.join(d, fn)))
            elif "公式大全" in fn or "公式速查" in fn:
                candidates.append((1, os.path.join(d, fn)))
    candidates.sort()
    return candidates[0][1] if candidates else None


def main():
    parser = argparse.ArgumentParser(description="公式完整性审计")
    parser.add_argument("--root", default=".", help="课程项目根目录")
    parser.add_argument("--report", default=None, help="报告输出路径")
    parser.add_argument("--no-write", action="store_true", help="只打印不写文件")
    parser.add_argument("--only", default=None, help="只审计指定章号，如 3 或 3,4")
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("根目录不存在：%s" % root)
        return 0

    only = None
    if args.only:
        only = {int(x) for x in re.split(r"[,\s]+", args.only.strip()) if x}

    chapter_dirs = find_chapter_dirs(root)
    book_path = locate_formula_book(root)
    book_sections = split_formula_book(read_text(book_path)) if book_path else {}

    chapters = sorted(set(chapter_dirs) | set(book_sections))
    if only:
        chapters = [c for c in chapters if c in only]

    rows = []          # (章号, 应含, 已覆盖, 缺失列表, 目录状态, 大全状态)
    fmt_problems = []  # (文件, 问题)

    for no in chapters:
        anchors = CHAPTER_ANCHORS.get(no, [])
        total = len(anchors)
        missing_all = []

        # 1) 章节目录合并文本
        if no in chapter_dirs:
            dir_text = collect_markdown(chapter_dirs[no])
            missing_dir = check_anchors(dir_text, anchors)
            for fn in sorted(os.listdir(chapter_dirs[no])):
                if fn.lower().endswith(".md"):
                    fp = os.path.join(chapter_dirs[no], fn)
                    for iss in format_issues(read_text(fp)):
                        fmt_problems.append((fp, iss))
        else:
            missing_dir = [label for label, _ in anchors]

        # 2) 公式大全对应章节
        if no in book_sections:
            missing_book = check_anchors(book_sections[no], anchors)
        else:
            missing_book = [label for label, _ in anchors]

        # 合并：两者都缺才算"全局缺失"
        for label, _ in anchors:
            if label in missing_dir and label in missing_book:
                missing_all.append(label)

        covered = total - len(missing_all)
        rows.append((no, total, covered, missing_all, len(missing_dir), len(missing_book)))

    if book_path:
        for iss in format_issues(read_text(book_path)):
            fmt_problems.append((book_path, iss))

    # ---------------- 标准输出 ----------------
    print("===== 公式完整性审计 =====")
    for no, total, covered, missing, md_, mb_ in rows:
        print("第 %d 章：应含 %d 项，覆盖 %d 项，缺失 %d 项（章节缺 %d / 大全缺 %d）"
              % (no, total, covered, len(missing), md_, mb_))
        for item in missing:
            print("    - %s" % item)
    print("格式问题：%d" % len(fmt_problems))
    for path, iss in fmt_problems:
        print("    ! %s：%s" % (os.path.relpath(path, root), iss))

    if args.no_write:
        return 0

    # ---------------- 写报告 ----------------
    report_path = args.report or os.path.join(root, "学习资料", "公式完整性审计报告.md")
    os.makedirs(os.path.dirname(report_path), exist_ok=True)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    total_anchor = sum(r[1] for r in rows)
    total_missing = sum(len(r[3]) for r in rows)

    lines = []
    lines.append("# 公式完整性审计报告")
    lines.append("")
    lines.append("> 生成时间：%s  " % now)
    lines.append("> 审计工具：`math-formula-audit`  ")
    lines.append("> 审计范围：章节目录 `第N章_*` 与公式大全 `%s`  " % (os.path.basename(book_path) if book_path else "（未找到）"))
    lines.append("> 判定口径：**章节正文与公式大全同时缺失**才计为全局缺失；同义写法命中任一即视为覆盖。")
    lines.append("")
    lines.append("## 一、总览")
    lines.append("")
    lines.append("| 章节 | 应含条目 | 已覆盖 | 全局缺失 | 章节目录缺 | 公式大全缺 |")
    lines.append("|---|---|---|---|---|---|")
    for no, total, covered, missing, md_, mb_ in rows:
        lines.append("| 第 %d 章 | %d | %d | %d | %d | %d |" % (no, total, covered, len(missing), md_, mb_))
    lines.append("| **合计** | **%d** | **%d** | **%d** | — | — |" % (total_anchor, total_anchor - total_missing, total_missing))
    lines.append("")
    lines.append("## 二、缺失明细与补全建议")
    lines.append("")

    if total_missing == 0:
        lines.append("全部章节的必备公式条目均已覆盖，**无缺失**。")
        lines.append("")
    else:
        for no, total, covered, missing, md_, mb_ in rows:
            if not missing:
                continue
            lines.append("### 第 %d 章（缺 %d 项）" % (no, len(missing)))
            lines.append("")
            for item in missing:
                lines.append("- **%s**：章节正文与公式大全均未检出，建议在公式大全该章补写对应公式，并在章节点补充推导。" % item)
            lines.append("")

    lines.append("## 三、格式检查")
    lines.append("")
    if fmt_problems:
        lines.append("| 文件 | 问题 |")
        lines.append("|---|---|")
        for path, iss in fmt_problems:
            lines.append("| `%s` | %s |" % (os.path.relpath(path, root).replace("\\", "/"), iss))
    else:
        lines.append("所有 Markdown 文件的 `$$` 与代码围栏均成对，无格式问题。")
    lines.append("")
    lines.append("## 四、结论")
    lines.append("")
    if total_missing == 0 and not fmt_problems:
        lines.append("本次审计**通过**：%d 个必备公式条目全部覆盖，格式无误。" % total_anchor)
    else:
        lines.append("本次审计发现 **%d 项公式缺失**、**%d 处格式问题**，建议按上文清单补全后重跑本脚本直至归零。" % (total_missing, len(fmt_problems)))
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("_本报告由 `math-formula-audit` 自动生成；脚本只读源文件，不修改任何课程资料。_")

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("报告已写入：%s" % report_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
