#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可打印试卷 docx 的八项校验。

为什么要有它：试卷 docx 的错法都很"安静"——
卷面里混进一行解析（答案提前剧透）、表格少了一个、页宽是 Letter 不是 A4、
字号被某段悄悄改小、题干被截断、`**加粗**` 这种 Markdown 标记原样进了 Word（不渲染，就是四个星号）。
这些在 Word 里翻一遍看不出来，打出来才发现。

用法：
    python audit_paper_docx.py --docx 卷面.docx --expect _expect.json
    python audit_paper_docx.py --docx 卷面.docx --expect _expect.json --kind answers
    python audit_paper_docx.py --selftest        # 造 8 个夹具自检

退出码：0 全过；1 有 FAIL。

expect.json 由 build_paper_docx.py 自动生成，形如：
    {"kind":"paper", "total_score":100, "tables":2, "sizes":[21,24,28],
     "stems":["题干1","题干2"], "answers":["解析1"], "code_lines":["int main()"]}
"""

import argparse
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# A4 = 210mm x 297mm，换算成 twips（1mm ≈ 56.6929 twips）
A4_W, A4_H = 11906, 16838
PAGE_TOL = 60          # 允许 ±1mm 的排版误差
MIN_ANSWER_LEN = 12    # 短于此的解析片段不参与"泄漏"判定（太短必然误报）
ALLOWED_SIZES = {18, 21, 24, 28, 32, 36, 44}   # 半磅：9/10.5/12/14/16/18/22pt

# 不该出现在 Word 正文里的 Markdown 残渣
MD_MARKS = ("**", "##", "|---", "| ---", "](", "<details>", "<summary>")


def norm(s):
    """归一化：压空白、把连续下划线折成一个 token。

    源 md 里填空题下划线有 6 个、排出来可能是 7 个，不归一就会被判成"题干缺失"。
    """
    s = re.sub(r"_{3,}", "<BLANK>", s)
    s = re.sub(r"[ \t\u3000]+", " ", s)
    return s.strip()


def read_docx(path):
    """读 docx，返回 {text, paras, tables, pagesize, footer_has_page, sizes, ok, err}。"""
    info = {"text": "", "paras": [], "tables": 0, "pagesize": None,
            "footer_has_page": False, "sizes": set(), "ok": False, "err": ""}
    if not os.path.isfile(path):
        info["err"] = "文件不存在"
        return info
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        info["err"] = "不是合法 docx（zip 打不开）"
        return info

    names = zf.namelist()
    if "word/document.xml" not in names:
        info["err"] = "缺 word/document.xml"
        return info

    try:
        root = ET.fromstring(zf.read("word/document.xml"))
    except ET.ParseError as e:
        info["err"] = "document.xml 不是合法 XML：%s" % e
        return info

    paras = []
    for p in root.iter(W + "p"):
        txt = "".join(t.text or "" for t in p.iter(W + "t"))
        paras.append(txt)
    info["paras"] = paras
    info["text"] = "\n".join(paras)
    info["tables"] = len(list(root.iter(W + "tbl")))

    for sz in root.iter(W + "sz"):
        v = sz.get(W + "val")
        if v and v.isdigit():
            info["sizes"].add(int(v))

    for pgsz in root.iter(W + "pgSz"):
        w, h = pgsz.get(W + "w"), pgsz.get(W + "h")
        if w and h:
            info["pagesize"] = (int(w), int(h))
            break

    for n in names:
        if n.startswith("word/footer") and n.endswith(".xml"):
            try:
                ftxt = zf.read(n).decode("utf-8", "ignore")
            except OSError:
                continue
            if re.search(r"PAGE", ftxt):
                info["footer_has_page"] = True
                break

    info["ok"] = True
    return info


def check(doc, exp, kind="paper"):
    """跑八项检查，返回 [(编号, 名称, 是否通过, 说明)]。"""
    res = []
    text = norm(doc["text"]).replace("\n", " ")

    # 1 可打开
    res.append(("1", "文件可解析", doc["ok"], doc["err"] or "zip/XML 正常"))

    # 2 题干逐字（归一化后包含）
    stems = exp.get("stems") or []
    miss = [s for s in stems if norm(s) and norm(s) not in text]
    res.append(("2", "题干逐字在册", not miss,
                "共 %d 条，缺 %d 条%s" % (len(stems), len(miss),
                                          "：" + miss[0][:30] if miss else "")))

    # 3 答案不泄漏（卷面）/ 答案覆盖（答案册）
    answers = [norm(a) for a in (exp.get("answers") or [])]
    answers = [a for a in answers if len(a) >= MIN_ANSWER_LEN]
    if kind == "paper":
        # 解析片段若同时出现在题干里，就无法区分是泄漏还是题干原文，跳过
        leak = []
        for a in answers:
            if any(a in norm(s) for s in stems):
                continue
            if a in text:
                leak.append(a)
        res.append(("3", "卷面零泄漏", not leak,
                    "比对 %d 条解析片段，泄漏 %d 条" % (len(answers), len(leak))))
    else:
        miss_a = [a for a in answers if a not in text]
        res.append(("3", "答案册覆盖", not miss_a,
                    "比对 %d 条，缺 %d 条" % (len(answers), len(miss_a))))

    # 4 表格数
    want_t = exp.get("tables")
    if want_t is None:
        res.append(("4", "表格数一致", True, "未声明，跳过"))
    else:
        res.append(("4", "表格数一致", doc["tables"] == want_t,
                    "期望 %d，实际 %d" % (want_t, doc["tables"])))

    # 5 代码块首行在册
    code = exp.get("code_lines") or []
    miss_c = [c for c in code if norm(c) and norm(c) not in text]
    res.append(("5", "代码块在册", not miss_c,
                "共 %d 条，缺 %d 条" % (len(code), len(miss_c))))

    # 6 A4 + 页脚页码域
    ps = doc["pagesize"]
    a4 = ps is not None and abs(ps[0] - A4_W) <= PAGE_TOL and abs(ps[1] - A4_H) <= PAGE_TOL
    detail = "页宽高 %s" % (("%d×%d" % ps) if ps else "未读到 pgSz")
    if not doc["footer_has_page"]:
        detail += "；页脚无 PAGE 域"
    res.append(("6", "A4 与页脚页码", a4 and doc["footer_has_page"], detail))

    # 7 字号白名单
    allow = set(exp.get("sizes") or ALLOWED_SIZES)
    bad = sorted(s for s in doc["sizes"] if s not in allow)
    res.append(("7", "字号在白名单", not bad,
                "越界字号 %s（半磅）" % bad if bad else "字号 %s" % sorted(doc["sizes"])))

    # 8 Markdown 残渣
    hits = [m for m in MD_MARKS if m in doc["text"]]
    res.append(("8", "无 Markdown 残渣", not hits,
                "命中 %s" % hits if hits else "干净"))

    return res


def report(rows, path):
    """打印并返回是否有 FAIL。"""
    print("校验：%s" % os.path.basename(path))
    fail = 0
    for no, name, ok, detail in rows:
        print("  %s %s. %-14s %s" % ("PASS" if ok else "FAIL", no, name, detail))
        if not ok:
            fail += 1
    print("  ---- %d 项，FAIL %d 项" % (len(rows), fail))
    return fail == 0


# ---------------------------------------------------------------- selftest

def _build_fixture(path, mutate=None):
    """用 python-docx 造一份"合格卷面"，再按 mutate 故意弄坏某一处。"""
    from docx import Document
    from docx.shared import Mm, Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    mutate = mutate or (lambda d: None)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)

    def para(text, pt=12):
        """加一段并把整段字号设成 pt（半磅 = pt*2）。"""
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.font.size = Pt(pt)
        return p

    # 页脚 PAGE 域
    fp = sec.footer.paragraphs[0]
    run = fp.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run._r.addnext(fld)

    para("数据结构 期末练习卷 第1套", 16)
    para("一、单项选择题", 14)

    para("1. 在有 n 个结点的二叉链表中有多少个空指针域？")
    para("A. n-1　　B. n+1　　C. n　　 D. 2n")

    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "排序方法"
    t.cell(0, 1).text = "平均时间"
    t.cell(1, 0).text = "快速排序"
    t.cell(1, 1).text = "O(nlogn)"

    para("int main() { return 0; }")

    if mutate == "md":
        para("注意：**原文照录自卷01**")
    elif mutate == "letter":
        sec.page_width, sec.page_height = Mm(216), Mm(279)
    elif mutate == "leak":
        para("解析：n+1 个空指针域，因为每个叶子结点有两个空链域。")
    elif mutate == "size":
        para("字号越界测试", 11)
    doc.save(path)


def selftest():
    """造夹具 → 逐项验证 8 项检查能真报错，而不是永远 PASS。"""
    import tempfile
    tmpdir = os.path.join(tempfile.gettempdir(), "wb-tmp")
    os.makedirs(tmpdir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="paperdocx_", dir=tmpdir)

    exp = {
        "kind": "paper", "tables": 1,
        "stems": ["在有 n 个结点的二叉链表中有多少个空指针域？"],
        "answers": ["n+1 个空指针域，因为每个叶子结点有两个空链域"],
        "code_lines": ["int main() { return 0; }"],
    }

    cases = [
        ("合格卷面", None, True),
        ("注入 Markdown", "md", False),
        ("页宽变 Letter", "letter", False),
        ("卷面泄漏解析", "leak", False),
        ("字号越界 9pt", "size", False),
    ]

    ok = True
    for title, mut, want_pass in cases:
        path = os.path.join(work, "t_%s.docx" % (mut or "good"))
        try:
            _build_fixture(path, mut)
        except ImportError:
            print("SKIP  自检需要 python-docx，当前解释器没有")
            return True
        rows = check(read_docx(path), exp)
        passed = all(r[2] for r in rows)
        good = passed == want_pass
        ok = ok and good
        print("%s %-16s 期望 %s 实际 %s" % ("PASS" if good else "FAIL", title,
                                            "通过" if want_pass else "报错",
                                            "通过" if passed else "报错"))
        if not good:
            for no, name, r_ok, detail in rows:
                if not r_ok:
                    print("        未按预期报错/误报：%s. %s %s" % (no, name, detail))

    # 缺题干 / 表格数不符：靠改 expect 验证
    path = os.path.join(work, "t_good.docx")
    doc = read_docx(path)
    bad_exp = dict(exp, stems=exp["stems"] + ["这道题根本不存在"])
    rows = check(doc, bad_exp)
    good = not all(r[2] for r in rows)
    ok = ok and good
    print("%s %-16s" % ("PASS" if good else "FAIL", "题干缺失应报错"))

    bad_exp = dict(exp, tables=3)
    rows = check(doc, bad_exp)
    good = not all(r[2] for r in rows)
    ok = ok and good
    print("%s %-16s" % ("PASS" if good else "FAIL", "表格数不符应报错"))

    # 答案册模式：答案在里面才算过
    rows = check(doc, exp, "answers")
    good = not all(r[2] for r in rows)   # 这份卷面里没有解析，答案册模式应报缺失
    ok = ok and good
    print("%s %-16s" % ("PASS" if good else "FAIL", "答案册缺解析应报错"))

    for fn in os.listdir(work):
        try:
            os.remove(os.path.join(work, fn))
        except OSError:
            pass
    try:
        os.rmdir(work)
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

    ap = argparse.ArgumentParser(description="可打印试卷 docx 八项校验")
    ap.add_argument("--docx")
    ap.add_argument("--expect")
    ap.add_argument("--kind", choices=["paper", "answers"], default=None)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(0 if selftest() else 1)

    if not a.docx or not a.expect:
        ap.error("需要 --docx 与 --expect（或用 --selftest）")

    with open(a.expect, encoding="utf-8") as f:
        exp = json.load(f)
    kind = a.kind or exp.get("kind", "paper")
    rows = check(read_docx(a.docx), exp, kind)
    sys.exit(0 if report(rows, a.docx) else 1)


if __name__ == "__main__":
    main()
