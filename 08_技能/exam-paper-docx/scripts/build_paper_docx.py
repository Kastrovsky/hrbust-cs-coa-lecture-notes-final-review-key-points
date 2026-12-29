#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一份试卷 spec（JSON）排成 A4 可打印的卷面 + 答案册两份 docx。

为什么要脚本而不是手搓：同一套卷子要同时满足"卷面不剧透答案""答案册逐题对齐"
"分页不浪费纸""选项不拆得难看"四件事，手改一次可以，改五套必错。

用法：
    python build_paper_docx.py --spec 卷01.json --out 打印卷/
    python build_paper_docx.py --selftest

产出（在 --out 目录下）：
    <标题>_卷面.docx   题干 + 选项 + 答题空间
    <标题>_答案册.docx 题干 + 答案 + 解析
    <标题>_expect.json 交给 audit_paper_docx.py 对账的期望值

spec 结构：
{
  "title": "数据结构 期末练习卷 第1套",
  "subject": "数据结构", "grade": "大二",
  "duration_min": 100, "total_score": 100,
  "sections": [
    {"name": "一、单项选择题", "score_each": 2, "page_break": false,
     "questions": [
       {"no": "1", "stem": "题干…", "options": ["A. …", "B. …"],
        "answer": "B", "explain": "解析…", "space": 2}
     ]},
    {"name": "五、算法设计题", "score_each": 15, "page_break": true,
     "questions": [
       {"no": "1", "stem": "…", "code": ["int f(int n) {", "}"], "space": 12,
        "answer": "…", "explain": "…", "table": [["a","b"],["1","2"]]}
     ]}
  ]
}
"""

import argparse
import json
import os
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt

# 版心宽度（pt）。A4 宽 21cm 减左右各 2.2cm ≈ 16.6cm ≈ 470pt。
TEXT_WIDTH = 470.0
CJK_PT, ASCII_PT = 12.0, 6.2      # 12pt 正文的估算字宽

SIZE_TITLE, SIZE_SECTION, SIZE_BODY = 32, 28, 21   # 半磅：16/14/10.5pt


def est_width(s):
    """估算一行文本的排版宽度（pt）。中文按全角、ASCII 按半角算。"""
    w = 0.0
    for ch in s:
        w += CJK_PT if ord(ch) > 0x2E80 else ASCII_PT
    return w


def set_font(run, size_half=None, bold=False, mono=False):
    """统一设字体：中文宋体、西文 Times New Roman；代码用等宽。"""
    run.font.name = "Consolas" if mono else "Times New Roman"
    run.font.bold = bold
    if size_half:
        run.font.size = Pt(size_half / 2)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), "Consolas" if mono else "宋体")


def para(doc, text="", size_half=SIZE_BODY, bold=False, mono=False,
         align=None, keep_next=False, space_after=4, indent=0):
    """加一个段落；keep_next 用于把"题干+选项+答题区"锁成一块，避免被页脚切断。"""
    p = doc.add_paragraph()
    if text:
        set_font(p.add_run(text), size_half, bold, mono)
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.keep_with_next = keep_next
    if indent:
        pf.first_line_indent = Pt(indent)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    return p


def add_page_field(paragraph):
    """在段落里插入 PAGE / NUMPAGES 域，Word 打开时自动算页码。"""
    for instr, pre in (("PAGE", "第 "), ("NUMPAGES", " / 共 ")):
        if pre:
            set_font(paragraph.add_run(pre), 18)
        r = paragraph.add_run()
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), instr)
        r._r.addnext(fld)
    set_font(paragraph.add_run(" 页"), 18)


def add_table(doc, rows):
    """把二维列表排成带边框的表格。"""
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            cell.text = ""
            set_font(cell.paragraphs[0].add_run(str(cell)), SIZE_BODY)
    return t


def layout_options(doc, options):
    """选项排一行还是分行，按**估算宽度**判，不按字数。

    按字数判会把 `A. n·log₂n` 这种短选项也拆成四行——它宽度小但字符不少。
    """
    if not options:
        return
    one_line = "　　".join(options)
    if est_width(one_line) <= TEXT_WIDTH:
        para(doc, one_line, keep_next=True)
    else:
        for i, opt in enumerate(options):
            para(doc, opt, keep_next=(i < len(options) - 1))


def build_question(doc, q, with_answer, score):
    """排一道题。with_answer=False 时排答题空间，True 时排答案与解析。"""
    no = q.get("no", "")
    head = ("%s. " % no) if no else ""
    para(doc, head + q.get("stem", ""), keep_next=True)

    if q.get("table"):
        add_table(doc, q["table"])

    if q.get("code"):
        for line in q["code"]:
            para(doc, line, mono=True, keep_next=True, space_after=0)

    if with_answer:
        para(doc, "【答案】" + str(q.get("answer", "（略）")), bold=True)
        if q.get("explain"):
            para(doc, "【解析】" + q["explain"])
        return

    layout_options(doc, q.get("options") or [])
    # 答题区：空段落 + keep_with_next 链，让"题干+书写空间"整体挪页
    n = int(q.get("space", 2))
    for i in range(n):
        p = para(doc, "", keep_next=(i < n - 1), space_after=0)
        p.paragraph_format.line_spacing = Pt(24)


def build(spec, outdir):
    """生成卷面、答案册、expect.json 三个文件，返回路径列表。"""
    os.makedirs(outdir, exist_ok=True)
    title = spec.get("title", "练习卷")
    safe = "".join(c for c in title if c not in '\\/:*?"<>|').replace(" ", "_")

    total = 0
    for sec in spec.get("sections", []):
        per = sec.get("score_each", 0)
        for q in sec.get("questions", []):
            total += q.get("score", per)
    want = spec.get("total_score")
    if want is not None and total != want:
        raise SystemExit("分值合计 %s ≠ 声明 %s，先改 spec 再排" % (total, want))

    stems = [q.get("stem", "") for s in spec.get("sections", []) for q in s.get("questions", [])]
    explains = [q.get("explain", "") for s in spec.get("sections", []) for q in s.get("questions", [])]
    tables = sum(1 for s in spec.get("sections", []) for q in s.get("questions", []) if q.get("table"))
    code = [q["code"][0] for s in spec.get("sections", []) for q in s.get("questions", [])
            if q.get("code")]

    outputs = []
    for kind in ("paper", "answers"):
        doc = Document()
        sec0 = doc.sections[0]
        sec0.page_width, sec0.page_height = Mm(210), Mm(297)      # A4
        sec0.left_margin = sec0.right_margin = Cm(2.2)            # 版心 16.6cm
        sec0.top_margin = sec0.bottom_margin = Cm(2.0)

        head = doc.add_paragraph()
        head.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(head.add_run(title + ("（答案册）" if kind == "answers" else "")),
                 SIZE_TITLE, bold=True)

        meta = "%s · %s ｜ 满分 %s 分 ｜ %s 分钟 ｜ 姓名 ______ 学号 ______" % (
            spec.get("subject", ""), spec.get("grade", ""),
            want if want is not None else total, spec.get("duration_min", "—"))
        para(doc, meta, align="center", space_after=10)

        add_page_field(sec0.footer.paragraphs[0])
        sec0.footer.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

        for sec in spec.get("sections", []):
            p = para(doc, sec.get("name", ""), SIZE_SECTION, bold=True,
                     keep_next=True, space_after=6)
            # 只给"应用题/设计题"分页：每个大题都强制分页会把半页留白印成废纸
            p.paragraph_format.page_break_before = bool(sec.get("page_break"))
            for q in sec.get("questions", []):
                build_question(doc, q, kind == "answers", sec.get("score_each", 0))

        # 文档属性：python-docx 默认 author/comments 是库名，打印件里属无关元数据
        cp = doc.core_properties
        cp.author = spec.get("subject", "")
        cp.comments = ""
        cp.last_modified_by = spec.get("subject", "")

        path = os.path.join(outdir, "%s_%s.docx" % (safe, "卷面" if kind == "paper" else "答案册"))
        doc.save(path)
        outputs.append(path)

    exp = {"kind": "paper", "total_score": want if want is not None else total,
           "tables": tables, "sizes": [SIZE_TITLE, SIZE_SECTION, SIZE_BODY],
           "stems": stems, "answers": explains, "code_lines": code}
    epath = os.path.join(outdir, "%s_expect.json" % safe)
    with open(epath, "w", encoding="utf-8") as f:
        json.dump(exp, f, ensure_ascii=False, indent=1)
    outputs.append(epath)

    print("已生成 %d 个文件（%d 题，%s 分）" % (len(outputs), len(stems), exp["total_score"]))
    for p in outputs:
        print("  " + p)
    return outputs


# ---------------------------------------------------------------- selftest

def selftest():
    """造一份 2 大题 3 题的 spec，排出来再交给审计脚本对账。"""
    import tempfile

    tmpdir = os.path.join(tempfile.gettempdir(), "wb-tmp")
    os.makedirs(tmpdir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="paperbuild_", dir=tmpdir)

    spec = {
        "title": "自检用 练习卷 第1套", "subject": "数据结构", "grade": "大二",
        "duration_min": 100, "total_score": 19,
        "sections": [
            {"name": "一、单项选择题", "score_each": 2, "page_break": False,
             "questions": [
                 {"no": "1", "stem": "在有 n 个结点的二叉链表中有多少个空指针域？",
                  "options": ["A. n-1", "B. n+1", "C. n", "D. 2n"],
                  "answer": "B", "explain": "每个结点两个指针域，n 个结点共 2n 个，其中 n-1 条边占掉 n-1 个。",
                  "space": 1},
                 {"no": "2", "stem": "下列排序方法中哪一个是稳定的？",
                  "options": ["A. 快速排序", "B. 堆排序", "C. 归并排序", "D. 希尔排序"],
                  "answer": "C", "explain": "归并排序合并时相同元素保持原有先后次序，因此稳定。", "space": 1},
             ]},
            {"name": "五、算法设计题", "score_each": 15, "page_break": True,
             "questions": [
                 {"no": "1", "stem": "写出单链表就地逆置的算法，并给出时间与空间复杂度。",
                  "code": ["void reverse(LinkList L) {", "    /* 头插法重建 */", "}"],
                  "answer": "头插法重建，O(n) 时间、O(1) 空间。",
                  "explain": "逐个摘下结点插到表头之后，指针只走一遍，不需要额外结点。",
                  "space": 6},
             ]},
        ],
    }
    spath = os.path.join(work, "spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)

    outs = build(spec, work)
    exp_path = [p for p in outs if p.endswith("_expect.json")][0]
    paper = [p for p in outs if p.endswith("_卷面.docx")][0]
    answers = [p for p in outs if p.endswith("_答案册.docx")][0]

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import audit_paper_docx as A

    ok = True
    with open(exp_path, encoding="utf-8") as f:
        exp = json.load(f)
    for path, kind in ((paper, "paper"), (answers, "answers")):
        rows = A.check(A.read_docx(path), exp, kind)
        bad = [r for r in rows if not r[2]]
        print("%s %-6s %s" % ("PASS" if not bad else "FAIL", kind,
                              "8 项全过" if not bad else "；".join("%s. %s" % (b[0], b[1]) for b in bad)))
        ok = ok and not bad

    # 分值不符必须拒排
    bad_spec = dict(spec, total_score=100)
    try:
        build(bad_spec, os.path.join(work, "bad"))
        print("FAIL 分值不符应拒排")
        ok = False
    except SystemExit:
        print("PASS 分值不符已拒排")

    for root, _dirs, files in os.walk(work, topdown=False):
        for fn in files:
            try:
                os.remove(os.path.join(root, fn))
            except OSError:
                pass
        try:
            os.rmdir(root)
        except OSError:
            pass

    print("-" * 56)
    print("自检 %s" % ("全过" if ok else "有失败"))
    return ok


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

    ap = argparse.ArgumentParser(description="试卷 spec → A4 卷面 + 答案册 docx")
    ap.add_argument("--spec")
    ap.add_argument("--out", default="打印卷")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(0 if selftest() else 1)
    if not a.spec:
        ap.error("需要 --spec（或用 --selftest）")

    with open(a.spec, encoding="utf-8") as f:
        build(json.load(f), a.out)


if __name__ == "__main__":
    main()
