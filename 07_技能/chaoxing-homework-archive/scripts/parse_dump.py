#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""parse_dump.py —— 把超星作业抓取得到的 aN.json 解析成结构化题目，并生成 Markdown 骨架。

用法：
    python parse_dump.py a1.json                  # 打印概览（题型分布、含图题号、答案齐全度）
    python parse_dump.py a1.json --skeleton out.md --title "章节测试-第5章2-1" --chapter 第5章
    python parse_dump.py a1.json --json out.json   # 输出规整后的 JSON，供后续脚本消费
    python parse_dump.py --selftest                 # 内置样例自检

设计要点（都是踩过的坑）：
    1. 抓取落盘的内容常被「双重 JSON 编码」，必须先 json.loads 两次。
    2. 简答题的 "1. (简答题)" 只有题型没有分值；选择题是 "(单选题, 1分)"，两种都要认。
    3. 题干可能和 "N. (单选题, 1分)" 在同一行，不能整行丢掉，要剥前缀后保留剩余部分。
    4. 选项既可能是 "A" 也可能是 "A." 开头；选项正文为空 → 该项是图片（公式/结构图）。
    5. 已完成作业才有 "我的答案/正确答案/得分"；未交作业只有题目。
    6. 偶尔会串进半截 "正确答案：C、D你" 这类文本（全角冒号、字母后带残留），
       判为污染：只记录、标 suspect，绝不采信。
"""
import argparse
import json
import re
import sys

# ---------- 正则 ----------

LETTER = r"[A-H]"
OPT_HEAD = re.compile(r"^(" + LETTER + r")\s*[.、]?\s*$")
# 答案字母既可能是连写 "ABCD"，也可能是分隔 "A、B"；分隔符必须可选，
# 否则 "正确答案:ABCD" 只会吃到 "A"，剩下 "BCD" 被误判成串行污染。
_LETTERS = LETTER + r"(?:\s*[、,，]?\s*" + LETTER + r")*"
MINE = re.compile(r"^我的答案\s*[:：]?\s*(" + _LETTERS + r")?\s*[;；]?\s*$")
CORRECT = re.compile(r"^正确答案\s*[:：]\s*(" + _LETTERS + r")")
SCORE = re.compile(r"^(\d+(?:\.\d+)?)\s*分$")
TYPE_HINT = re.compile(r"\(\s*(单选题|多选题|判断题|填空题|简答题)\s*(?:[,，]\s*(\d+(?:\.\d+)?)\s*分)?\s*\)")
NOISE = {"AI讲解", "AI解析", "查看解析", "答案解析", "解析"}
ANSWER_STOP = re.compile(r"^(我的答案|正确答案)")


def _norm_letters(s):
    return re.sub(r"[^A-H]", "", s or "")


def load_dump(path):
    """读入抓取结果，兼容双重 JSON 编码。"""
    raw = open(path, encoding="utf-8").read().strip()
    data = json.loads(raw)
    if isinstance(data, str):
        data = json.loads(data)
    return data


def parse_one(text):
    """解析单题的扁平化文本，返回 dict。"""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln]
    # 去掉 RTL/LTR 控制符，它们会让题干看起来"少了字"
    lines = [re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", ln) for ln in lines]

    q = {"type": None, "score": None, "stem": "", "options": [],
         "answer": "", "mine": "", "mine_text": "", "earned": None,
         "answer_source": "none", "image_options": [], "warnings": []}

    m = TYPE_HINT.search(text)
    if m:
        q["type"] = m.group(1)
        q["score"] = float(m.group(2)) if m.group(2) else None

    # ---- 题干：剥掉首行的 "N." 与题型提示，保留同行剩余内容 ----
    stem_parts, i = [], 0
    if lines and re.match(r"^\d+\.", lines[0]):
        first = TYPE_HINT.sub("", re.sub(r"^\d+\.\s*", "", lines[0])).strip()
        if first:
            stem_parts.append(first)
        i = 1
    while i < len(lines) and not OPT_HEAD.match(lines[i]) and not ANSWER_STOP.match(lines[i]):
        stem_parts.append(lines[i])
        i += 1
    q["stem"] = " ".join(s for s in stem_parts if s).strip()

    # ---- 选项与答案区 ----
    cur = None
    for ln in lines[i:]:
        head = OPT_HEAD.match(ln)
        if head:
            cur = {"letter": head.group(1), "text": ""}
            q["options"].append(cur)
            continue
        mm = MINE.match(ln)
        if mm and mm.group(1) is not None:
            q["mine"] = _norm_letters(mm.group(1))
            cur = None
            continue
        if ln.startswith("我的答案"):
            cur = None  # 简答题：正文后面统一收进 mine_text
            continue
        mc = CORRECT.match(ln)
        if mc:
            q["answer"] = _norm_letters(mc.group(1))
            leftover = ln[mc.end():].strip()
            # 正常情况残留是 ":选项内容;" ；全角冒号 + 字母后跟汉字 = 串行污染
            if leftover == "" or leftover.startswith(":") or leftover.startswith("："):
                q["answer_source"] = "platform"
            else:
                q["answer_source"] = "suspect"
                q["warnings"].append("答案行残留 %r，疑似页面内容串行" % leftover)
            if "：" in ln.split(mc.group(1))[0]:
                q["warnings"].append("答案行用全角冒号，需回页面核对")
            cur = None
            continue
        sc = SCORE.match(ln)
        if sc:
            q["earned"] = float(sc.group(1))
            cur = None
            continue
        if ln in NOISE:
            cur = None
            continue
        if cur is not None:
            cur["text"] = (cur["text"] + " " + ln).strip()
        elif q["answer"] and (ln.startswith(":") or ln.startswith("：")):
            continue  # 答案内容行，丢弃
        elif not q["options"] and not q["answer"]:
            q["mine_text"] = (q["mine_text"] + "\n" + ln).strip()

    q["image_options"] = [o["letter"] for o in q["options"] if o["text"] == ""]
    letters = [o["letter"] for o in q["options"]]
    if len(set(letters)) != len(letters):
        q["warnings"].append("选项字母重复（%s），疑似页面结构串行" % "".join(letters))
    return q


def parse_dump(data):
    out = []
    for idx, item in enumerate(data.get("qs", []), 1):
        q = parse_one(item.get("x", ""))
        q["no"] = idx
        if not q["type"] and item.get("t"):
            q["type"] = item["t"]
        out.append(q)
    return {"n": data.get("n", len(out)), "qs": out}


# ---------- 输出 ----------

def summary(p):
    qs = p["qs"]
    L = ["题量：%d" % len(qs)]
    dist = {}
    for q in qs:
        dist[q["type"] or "未知"] = dist.get(q["type"] or "未知", 0) + 1
    L.append("题型分布：" + "，".join("%s %d" % (k, v) for k, v in dist.items()))

    img_in_opt = [q["no"] for q in qs if q["image_options"]]
    L.append("选项为图片的题号：%s" % (img_in_opt if img_in_opt else "无"))
    short_stem = [q["no"] for q in qs if len(q["stem"]) < 4]
    if short_stem:
        L.append("题干疑似缺失（需人工补/截原图）：%s" % short_stem)

    have = [q for q in qs if q["answer"]]
    L.append("带平台答案：%d / %d" % (len(have), len(qs)))
    sus = [q["no"] for q in qs if q["answer_source"] == "suspect"]
    if sus:
        L.append("⚠ 答案可疑（疑似串行）：%s —— 必须回页面核对或按教材判定" % sus)
    dup = [q["no"] for q in qs if any("字母重复" in w for w in q["warnings"])]
    if dup:
        L.append("⚠ 选项结构异常：%s" % dup)

    earned = [q for q in qs if q["earned"] is not None]
    if earned:
        L.append("得分：%g / %g（%d 题有判分）"
                 % (sum(q["earned"] for q in earned),
                    sum(q["score"] or 0 for q in qs), len(earned)))
        wrong = [q["no"] for q in qs if q["earned"] == 0]
        if wrong:
            L.append("判错题号：%s" % wrong)
    return "\n".join(L)


def skeleton(p, title, chapter, prefix="chXX"):
    """生成 v2 骨架：题干=原图，答案与解析包在 <details> 内，逐题留章节链接位。"""
    qs = p["qs"]
    full = sum(q["score"] or 0 for q in qs)
    single = [q for q in qs if q["type"] == "单选题"]
    multi = [q for q in qs if q["type"] == "多选题"]
    other = [q for q in qs if q["type"] not in ("单选题", "多选题")]

    L = ["<!-- cx-archive: v2 stem=per-question -->", "",
         "# %s（%s）" % (title, chapter), "",
         "| 项目 | 内容 |", "|---|---|",
         "| 课程 | （待填） |",
         "| 题量 / 满分 | %d 题 / %g 分 |" % (len(qs), full),
         "| 状态 | （待填：已完成·得分 / 未交 / 待批阅） |",
         "| 来源 | 超星学习通 · 课程作业 |",
         "| 题干形态 | 作业原图（`assets/%s_qNN.png`），未作文字转述 |" % prefix,
         "| 整理时间 | （待填） |", "", "---", ""]

    def emit(group, header):
        if not group:
            return
        L.extend([header, ""])
        for q in group:
            no = q["no"]
            L.append("### 第 %d 题" % no)
            L.append("")
            L.append("![第%d题原图](assets/%s_q%02d.png)" % (no, prefix, no))
            L.append("")
            L.append("<details>")
            L.append("<summary>展开答案与解析</summary>")
            L.append("")
            L.append("**答案**：%s" % (q["answer"] or "（待填）"))
            L.append("")
            L.append("**解析**：（待填：为什么是这个答案，每个错项错在哪）")
            L.append("")
            L.append("**拓展**：（待填：这道题牵出的同类考点 / 变式 / 易混概念）")
            L.append("")
            L.append("**知识总结**：（待填：可脱离本题阅读、能直接背的结论）")
            L.append("")
            L.append("**对应章节**：（待填：链接到 ../第N章_xxx/N.M_yyy.md）")
            L.append("")
            L.append("</details>")
            L.append("")
            # 平台题干只作备查注释，不上屏——题干以原图为准
            stem = (q["stem"] or "").replace("--", "—")
            if q["image_options"]:
                stem += " ［选项含图片：%s］" % "、".join(q["image_options"])
            L.append("<!-- 平台题干（备查，不上屏）：%s -->" % stem[:300])
            L.extend(["", "---", ""])

    emit(single, "## 一、单选题（%d 题，每题 1 分）" % len(single))
    emit(multi, "## 二、多选题（%d 题，每题 2 分）" % len(multi))
    if other:
        L.extend(["## 三、其他题型（%d 题）" % len(other), ""])
        for q in other:
            L.append("### 第 %d 题" % q["no"])
            L.append("")
            L.append("![第%d题原图](assets/%s_q%02d.png)" % (q["no"], prefix, q["no"]))
            L += ["", "<details>", "<summary>展开答案与解析</summary>", ""]
            if q["mine_text"]:
                L.extend(["**我的答卷**：", "", q["mine_text"], ""])
            L += ["**参考答案**：（待填）", "", "**拓展**：（待填）", "",
                  "**知识总结**：（待填）", "",
                  "**对应章节**：（待填）", "", "</details>", ""]
            L += ["---", ""]
    L += ["## 易错点汇总", "", "| 易错点 | 正确结论 |", "|---|---|",
          "| （待填） | （待填） |", ""]
    return "\n".join(L) + "\n"


# ---------- 自检 ----------

SELFTEST = [
    # 1 未交作业：只有题目，选项正常
    dict(text="1. (单选题, 1分)\n\n以下哪种是块设备\n\nA\n\n磁盘\n\nB\n\n键盘",
         typ="单选题", nopt=2, first="磁盘", mine="", ans=""),
    # 2 已完成：我的答案 + 正确答案 + 得分（答案内容行要能正确丢弃）
    dict(text="5. (多选题, 2分)\n\n属于随机存取的是\n\nA.\n\nEPROM\n\nB.\n\nDRAM\n\n"
              "我的答案:AB\n:EPROM; DRAM;\n正确答案:B\n:DRAM;\n0分",
         typ="多选题", nopt=2, first="EPROM", mine="AB", ans="B"),
    # 3 题干与题型提示同行（最易丢题干的情形）
    dict(text="1. (单选题, 1分) 中断系统是由___实现的。\nA\n\n仅由软件\n\nB\n\n仅由硬件",
         typ="单选题", nopt=2, first="仅由软件", mine="", ans="", stem_has="中断系统"),
    # 4 简答题：无分值，我的答案是整段文字
    dict(text="2. (简答题)\n\nP66 3.4\n\n为什么要设置总线判优控制？\n\n我的答案：\n\n总线是共享的。",
         typ="简答题", nopt=0, first=None, mine="", ans="", stem_has="总线判优", mine_text_has="共享"),
    # 5 串行污染：全角冒号 + 字母后带汉字 + 选项字母重复
    dict(text="10. (多选题, 2分)\n\n按打字原理分类\n\nA.\n\nB.\n\nC.\n\nD.\n\n正确答案：C、D你\n\n"
              "A\n\n非击打式\n\nB\n\n击打式",
         typ="多选题", nopt=6, first=None, mine="", ans="CD", source="suspect"),
]


def selftest():
    bad = 0
    for i, c in enumerate(SELFTEST, 1):
        q = parse_one(c["text"])
        errs = []
        if q["type"] != c["typ"]:
            errs.append("type=%r" % q["type"])
        if len(q["options"]) != c["nopt"]:
            errs.append("nopt=%d" % len(q["options"]))
        if c["first"] is not None and (not q["options"] or q["options"][0]["text"] != c["first"]):
            errs.append("first=%r" % (q["options"][0]["text"] if q["options"] else None))
        if q["mine"] != c["mine"]:
            errs.append("mine=%r" % q["mine"])
        if q["answer"] != c["ans"]:
            errs.append("ans=%r" % q["answer"])
        if c.get("stem_has") and c["stem_has"] not in q["stem"]:
            errs.append("stem=%r" % q["stem"])
        if c.get("mine_text_has") and c["mine_text_has"] not in q["mine_text"]:
            errs.append("mine_text=%r" % q["mine_text"])
        if c.get("source") and q["answer_source"] != c["source"]:
            errs.append("source=%r" % q["answer_source"])
        ok = not errs
        print("%s  case%d  %s" % ("PASS" if ok else "FAIL", i, " ".join(errs) if errs else "ok"))
        if not ok:
            bad += 1
    print("自检：%d 例，FAIL %d" % (len(SELFTEST), bad))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description="解析超星作业抓取结果并生成 Markdown 骨架")
    ap.add_argument("dump", nargs="?", help="aN.json 路径")
    ap.add_argument("--json", dest="json_out", help="输出规整后的 JSON")
    ap.add_argument("--skeleton", help="输出 Markdown 骨架")
    ap.add_argument("--title", default="作业", help="骨架标题")
    ap.add_argument("--prefix", default="chXX", help="图片名前缀，如 ch05")
    ap.add_argument("--chapter", default="", help="骨架章节名")
    ap.add_argument("--selftest", action="store_true", help="跑内置样例自检")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(selftest())
    if not a.dump:
        ap.error("需要 aN.json 路径，或用 --selftest")

    p = parse_dump(load_dump(a.dump))
    print(summary(p))
    if a.json_out:
        open(a.json_out, "w", encoding="utf-8").write(
            json.dumps(p, ensure_ascii=False, indent=2))
        print("已写 %s" % a.json_out)
    if a.skeleton:
        open(a.skeleton, "w", encoding="utf-8").write(skeleton(p, a.title, a.chapter, a.prefix))
        print("已写骨架 %s" % a.skeleton)


if __name__ == "__main__":
    main()
