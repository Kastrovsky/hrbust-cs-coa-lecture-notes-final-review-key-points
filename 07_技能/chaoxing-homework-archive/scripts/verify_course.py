#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""超星作业归档：课程归属回验脚本。

用途
----
抓取作业前/交付前，确认「产物里的课程」与「用户给的课程链接」是同一门课。
超星一个账号下往往有几十门课，登录后如果直接点进课程列表里某一门，
很容易抓成别的课；题量、题号、答案全部合法，只有课程 ID 不对，
这类错误用 check_md.py（只查题目结构）是查不出来的。

两种用法
--------
1) 抓取阶段（主闸门，推荐）：--url 用户链接 + --claim-url 实际抓到的作业详情/课程页 URL。
   不要求产物里写任何链接或 ID，隐私友好，且能在抓第一份作业前就发现走错课程。
2) 交付阶段（辅助）：--url 用户链接 + --dir/--readme，比对 README 里声明的 courseid。

参数
----
--url            用户给的原始课程链接，从中解析 courseid / clazzid
--claim-url      抓取时实际访问的 URL，可重复传；从中解析 courseId 作为「实际课程」
--claim-courseid 直接给出实际课程 ID（没有 URL 时用）
--dir            作业目录，读取其中的 README.md
--readme         显式指定 README 路径，优先级高于 --dir
--json           以 JSON 输出结果，便于其他脚本消费
--selftest       跑内置用例，不访问磁盘

返回
----
退出码 0：一致或无歧义；退出码 1：发现课程归属不一致（FAIL）；
退出码 2：信息不足或参数错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# 匹配链接或文本里的 courseid=数字，兼容 &amp; 与大小写
RE_COURSE = re.compile(r"courseid\s*=\s*(\d+)", re.I)
RE_CLAZZ = re.compile(r"clazzid\s*=\s*(\d+)", re.I)


def parse_ids(url: str) -> dict:
    """从课程链接解析 courseid / clazzid。

    参数：url —— 超星课程页链接（可能带 enc、t 等一次性参数）。
    返回：{"courseid": str|None, "clazzid": str|None}。
    说明：同时用正则兜底，兼容链接被 HTML 转义（&amp;）或只给片段的情况。
    """
    cleaned = url.replace("&amp;", "&")
    out = {"courseid": None, "clazzid": None}
    try:
        qs = parse_qs(urlparse(cleaned).query)
        out["courseid"] = (qs.get("courseid") or [None])[0]
        out["clazzid"] = (qs.get("clazzid") or [None])[0]
    except ValueError:
        pass
    m = RE_COURSE.search(cleaned)
    if not out["courseid"] and m:
        out["courseid"] = m.group(1)
    m = RE_CLAZZ.search(cleaned)
    if not out["clazzid"] and m:
        out["clazzid"] = m.group(1)
    return out


def read_course_claim(readme: Path) -> dict:
    """从 README.md 读取产物自称的课程 ID 集合与课程名。

    参数：readme —— README.md 路径。
    返回：{"courseids": [...], "clazzids": [...], "title": str}。
    说明：只读文本，不修改任何文件；多处出现会去重并排序，便于稳定比对。
    """
    text = readme.read_text(encoding="utf-8", errors="replace")
    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line.lstrip("# ").strip()
            break
    return {
        "courseids": sorted(set(RE_COURSE.findall(text))),
        "clazzids": sorted(set(RE_CLAZZ.findall(text))),
        "title": title,
    }


def verify(url: str, readme: Path) -> dict:
    """比对用户链接与产物声明，给出 PASS / FAIL 结论。

    参数：url —— 用户给的原始课程链接；readme —— 产物 README.md 路径。
    返回：包含 status、fail 列表、warn 列表与双方 ID 的字典。
    判定：README 里出现的任何 courseid 与链接不一致即 FAIL（宁可误报，不可漏报）。
    """
    want = parse_ids(url)
    fail: list[str] = []
    warn: list[str] = []

    if not want["courseid"]:
        fail.append("用户链接里解析不到 courseid，请确认链接完整")
    if not readme.exists():
        fail.append(f"找不到 README：{readme}")
        return {"status": "FAIL", "fail": fail, "warn": warn, "want": want, "got": {}}

    got = read_course_claim(readme)
    if not got["courseids"]:
        warn.append("README 未写 courseid，无法机器回验；建议在「课程链接」里保留完整 URL")
    else:
        for cid in got["courseids"]:
            if want["courseid"] and cid != want["courseid"]:
                fail.append(
                    f"课程归属不一致：用户链接 courseid={want['courseid']}，"
                    f"README 写的是 courseid={cid}（{got['title']}）——很可能抓成了另一门课"
                )
    return {
        "status": "FAIL" if fail else "PASS",
        "fail": fail,
        "warn": warn,
        "want": want,
        "got": got,
    }


def verify_grab(user_url: str, claim_urls: list[str] | None = None,
                claim_courseid: str | None = None) -> dict:
    """抓取阶段回验：用户链接指向的课程，与真正抓到作业的那一门是否一致。

    参数：
        user_url —— 用户给的原始课程链接（期望课程）。
        claim_urls —— 实际抓取时浏览器地址栏 / iframe / 作业详情 URL，可多个。
        claim_courseid —— 没有 URL 时直接给实际课程 ID。
    返回：含 status / fail / warn / want_courseid / actual_courseids 的字典。

    说明：超星作业详情用 `courseId`（大写 I）、课程页用 `courseid`（小写），
    RE_COURSE 忽略大小写，两种都能取到。抓到多个不同课程 ID 一律判 FAIL，
    因为这说明抓取过程跨了课程，产物必然混杂。
    """
    want = parse_ids(user_url)["courseid"]
    actual: set[str] = set()
    for u in claim_urls or []:
        cid = parse_ids(u)["courseid"]
        if cid:
            actual.add(cid)
    if claim_courseid:
        actual.add(claim_courseid.strip())

    fail: list[str] = []
    warn: list[str] = []
    if not want:
        fail.append("用户链接里解析不到 courseid，无法回验课程归属")
    if not actual:
        fail.append("没有拿到任何「实际抓取课程 ID」——必须传入 --claim-url 或 --claim-courseid，"
                    "不允许跳过课程回验直接抓题")
    if want and actual:
        for cid in sorted(actual):
            if cid != want:
                fail.append(
                    f"抓错课程：用户链接 courseid={want}，但实际抓取页面是 courseId={cid}。"
                    f"立即停手，回到课程列表按 courseid 定位，不要继续抓题"
                )
        if len(actual) > 1:
            fail.append(f"抓取过程中出现了 {len(actual)} 个不同课程 ID {sorted(actual)}，产物会串课")
    elif not actual:
        warn.append("建议每抓一份作业都把该页 URL 追加进 --claim-url，留一条可复核的归属链")
    return {
        "status": "FAIL" if fail else "PASS",
        "fail": fail,
        "warn": warn,
        "want_courseid": want,
        "actual_courseids": sorted(actual),
    }


def selftest() -> int:
    """内置用例：正常一致、课程抓错、HTML 转义链接、README 缺 ID。

    返回：失败用例数（0 表示全部通过）。
    """
    import tempfile

    cases = []

    def run(name: str, url: str, readme_text: str, expect_fail: bool):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "README.md"
            p.write_text(readme_text, encoding="utf-8")
            r = verify(url, p)
            ok = (r["status"] == "FAIL") == expect_fail
            cases.append((name, ok, r["status"], [f[:60] for f in r["fail"]]))

    run(
        "一致-PASS",
        "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu?courseid=266652771&clazzid=153519265",
        "# 数据库系统 · 课程作业汇总\n\n- 课程链接：courseid=266652771\n",
        False,
    )
    run(
        "抓错课程-FAIL",
        "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu?courseid=266652771&clazzid=153519265",
        "# 计算机组成原理 · 课程作业汇总\n\n- 课程链接：courseid=244490449\n",
        True,
    )
    run(
        "HTML转义-PASS",
        "https://x/mycourse/stu?courseid=266652771&amp;clazzid=153519265",
        "# 数据库系统\n\n- 课程链接：courseid=266652771\n",
        False,
    )
    run(
        "README缺ID-WARN不FAIL",
        "https://x/stu?courseid=266652771",
        "# 数据库系统 · 课程作业汇总\n\n暂无链接\n",
        False,
    )
    run(
        "链接缺courseid-FAIL",
        "https://x/stu?clazzid=153519265",
        "# 数据库系统\n\n- 课程链接：courseid=266652771\n",
        True,
    )

    # 抓取阶段用例：用户链接 = 数据库系统(266652771)
    user = "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu?courseid=266652771&clazzid=153519265"
    grab_cases = [
        ("抓取-同课程-PASS",
         verify_grab(user, ["https://mooc1.chaoxing.com/mooc-ans/work/doHomeWorkNew"
                            "?courseId=266652771&classId=153519265&workId=1"]), False),
        ("抓取-走错课程-FAIL",
         verify_grab(user, ["https://mooc1.chaoxing.com/mooc-ans/work/doHomeWorkNew"
                            "?courseId=244490449&classId=155635765&workId=1"]), True),
        ("抓取-没回验-FAIL",
         verify_grab(user, []), True),
        ("抓取-跨课程混合-FAIL",
         verify_grab(user, ["x?courseId=266652771", "y?courseId=244490449"]), True),
        ("抓取-大写courseId兼容-PASS",
         verify_grab(user, [], "266652771"), False),
    ]
    for name, r, expect_fail in grab_cases:
        ok = (r["status"] == "FAIL") == expect_fail
        cases.append((name, ok, r["status"], [f[:60] for f in r["fail"]]))

    bad = 0
    for name, ok, status, fails in cases:
        print(("PASS  " if ok else "FAIL  ") + name + f"  status={status}")
        if not ok:
            bad += 1
            print("       ", fails)
    print(f"自检：{len(cases)} 例，FAIL {bad}")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description="超星作业归档：课程归属回验")
    ap.add_argument("--url", help="用户给的原始课程链接")
    ap.add_argument("--claim-url", action="append", default=[],
                    help="实际抓取页面 URL，可重复传（抓取阶段回验）")
    ap.add_argument("--claim-courseid", help="实际抓取课程 ID（无 URL 时用）")
    ap.add_argument("--dir", help="作业目录（读取其中 README.md）")
    ap.add_argument("--readme", help="显式指定 README 路径")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--selftest", action="store_true", help="跑内置用例")
    a = ap.parse_args()

    if a.selftest:
        return 1 if selftest() else 0
    if not a.url:
        print("FAIL  缺少 --url", file=sys.stderr)
        return 2

    # 抓取阶段：拿到任何 claim 就优先走主闸门，产物里不必写链接
    if a.claim_url or a.claim_courseid:
        r = verify_grab(a.url, a.claim_url, a.claim_courseid)
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(f"{r['status']}  期望 courseid={r['want_courseid']}  "
                  f"实际 courseId={','.join(r['actual_courseids']) or '(无)'}")
            for f in r["fail"]:
                print("  FAIL " + f)
            for w in r["warn"]:
                print("  WARN " + w)
        return 0 if r["status"] == "PASS" else 1

    readme = Path(a.readme) if a.readme else (Path(a.dir) / "README.md" if a.dir else None)
    if readme is None:
        print("FAIL  需要 --dir / --readme（交付阶段），或 --claim-url（抓取阶段）", file=sys.stderr)
        return 2

    r = verify(a.url, readme)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"{r['status']}  用户链接 courseid={r['want']['courseid']}  "
              f"README courseid={','.join(r['got'].get('courseids', [])) or '(未写)'}")
        for f in r["fail"]:
            print("  FAIL " + f)
        for w in r["warn"]:
            print("  WARN " + w)
    return 0 if r["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
