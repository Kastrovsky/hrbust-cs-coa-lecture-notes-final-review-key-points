#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付物对账：把文档里声称的事实与真实产物对起来。

两个子命令

    outputs   文档里每个 `<!-- verify: 命令 -->` 标记后的围栏块，
              逐行检查是否出现在该命令的真实 stdout 里。
    links     文档（或整个目录）里每个相对链接/图片路径是否真实存在。

退出码
    0  通过
    1  有对不上的行 / 有断链
    2  参数或执行出错（命令跑不起来、路径不合法）

参数
    outputs <doc> [--cwd DIR] [--timeout N]
    links   <path> [--ext md]
    --selftest   跑内置自检，不需要其它参数
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import urllib.parse

MARKER_RE = re.compile(r"<!--\s*verify:\s*(.+?)\s*-->")
FENCE_RE = re.compile(r"^```[^\n]*\n(.*?)^```", re.S | re.M)
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def parse_markers(text: str) -> list[tuple[str, str]]:
    """返回 [(命令, 该标记之后第一个围栏块的正文)]。

    只认「标记之后第一个围栏块」，这样文档里其它示意性代码块不会被误当成输出。
    """
    out: list[tuple[str, str]] = []
    for m in MARKER_RE.finditer(text):
        cmd = m.group(1).strip()
        rest = text[m.end():]
        fm = FENCE_RE.search(rest)
        if not fm:
            continue
        # 围栏块必须在下一个标记之前，否则说明这个标记下面没配输出
        nxt = MARKER_RE.search(rest)
        if nxt and nxt.start() < fm.start():
            continue
        out.append((cmd, fm.group(1)))
    return out


def run_capture(cmd: str, cwd: str, timeout: float) -> tuple[bool, str, str]:
    """执行命令并取 stdout；返回 (是否成功, stdout, 错误信息)。"""
    try:
        p = subprocess.run(
            cmd, shell=True, cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return False, "", f"命令无法执行：{e}"
    if p.returncode != 0:
        return False, p.stdout or "", f"退出码 {p.returncode}；stderr 前 300 字：{(p.stderr or '').strip()[:300]}"
    return True, p.stdout or "", ""


def cmd_outputs(doc: str, cwd: str | None, timeout: float) -> int:
    """逐块对账：标记 + 围栏块 vs 真实 stdout。"""
    if not os.path.isfile(doc):
        print(f"错误：文档不存在 -> {doc}", file=sys.stderr)
        return 2
    with open(doc, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    pairs = parse_markers(text)
    if not pairs:
        print(f"提示：{doc} 里没有 `<!-- verify: 命令 -->` 标记，未做输出对账。")
        return 0

    base = os.path.abspath(cwd) if cwd else os.path.dirname(os.path.abspath(doc))
    total_lines = 0
    missing_all: list[str] = []

    for idx, (cmd, block) in enumerate(pairs, 1):
        ok, stdout, err = run_capture(cmd, base, timeout)
        if not ok:
            print(f"[{idx}] 执行失败：{cmd}\n     {err}", file=sys.stderr)
            return 2

        stdout_norm = "\n".join(ln.rstrip() for ln in stdout.splitlines())
        missing: list[str] = []
        count = 0
        for raw in block.splitlines():
            line = raw.rstrip()
            if not line.strip():
                continue
            count += 1
            total_lines += 1
            if line.strip() not in stdout_norm:
                missing.append(line)

        if missing:
            print(f"[{idx}] {cmd} —— 文档块 {count} 行，其中 {len(missing)} 行在真实输出里找不到：")
            for ln in missing[:10]:
                print(f"      - {ln}")
            if len(missing) > 10:
                print(f"      …另有 {len(missing) - 10} 行")
            missing_all.extend(missing)
        else:
            print(f"[{idx}] {cmd} —— {count} 行全部命中 OK")

    if missing_all:
        print(f"\n结论：共 {total_lines} 行，{len(missing_all)} 行对不上。改文档，或先确认程序自身是否算错。")
        return 1
    print(f"\n结论：共 {total_lines} 行，0 缺失。")
    return 0


def collect_docs(path: str, ext: str) -> list[str]:
    """把单个文件或目录展开成待查文档列表。"""
    if os.path.isfile(path):
        return [path]
    out: list[str] = []
    for root, _dirs, files in os.walk(path):
        for name in files:
            if name.lower().endswith("." + ext.lower()):
                out.append(os.path.join(root, name))
    return sorted(out)


def cmd_links(path: str, ext: str) -> int:
    """查相对链接/图片路径是否真实存在。"""
    if not os.path.exists(path):
        print(f"错误：路径不存在 -> {path}", file=sys.stderr)
        return 2

    docs = collect_docs(path, ext)
    if not docs:
        print(f"错误：{path} 下没有 .{ext} 文件", file=sys.stderr)
        return 2

    broken: list[tuple[str, str]] = []
    checked = 0
    for doc in docs:
        with open(doc, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        base = os.path.dirname(os.path.abspath(doc))
        for m in LINK_RE.finditer(text):
            target = m.group(1).strip()
            if not target or target.startswith("#"):
                continue
            low = target.lower()
            if low.startswith(("http://", "https://", "mailto:", "data:", "ftp://")):
                continue
            clean = urllib.parse.unquote(target.split("#")[0].split("?")[0])
            if not clean:
                continue
            checked += 1
            resolved = clean if os.path.isabs(clean) else os.path.join(base, clean)
            if not os.path.exists(resolved):
                broken.append((doc, target))

    print(f"检查 {len(docs)} 个文档，{checked} 个相对链接。")
    if broken:
        for doc, target in broken:
            print(f"  断链  {os.path.basename(doc)}  ->  {target}")
        print(f"\n结论：{len(broken)} 条断链。")
        return 1
    print("\n结论：无断链。")
    return 0


def selftest() -> int:
    """自检：用临时目录造文档与程序，验两个子命令的通过与失败路径。"""
    import shutil
    import tempfile

    tmp_root = os.path.join(tempfile.gettempdir(), "wb-tmp")
    os.makedirs(tmp_root, exist_ok=True)
    base = tempfile.mkdtemp(dir=tmp_root, prefix="reconcile_selftest_")
    cases: list[tuple[str, bool]] = []
    py = sys.executable

    # 造一个会打印固定两行的"程序"
    prog = os.path.join(base, "demo.py")
    with open(prog, "w", encoding="utf-8") as f:
        f.write("print('v0 -> v2 : 10')\nprint('v0 -> v4 : 30')\n")

    # 用例 1：输出块与真实 stdout 一致 → outputs 应返回 0
    good = os.path.join(base, "good.md")
    with open(good, "w", encoding="utf-8") as f:
        f.write(f'<!-- verify: "{py}" demo.py -->\n```text\nv0 -> v2 : 10\nv0 -> v4 : 30\n```\n')
    rc = cmd_outputs(good, None, 60)
    cases.append(("输出块与 stdout 一致判通过", rc == 0))

    # 用例 2：文档里有一行是编的 → outputs 应返回 1
    bad = os.path.join(base, "bad.md")
    with open(bad, "w", encoding="utf-8") as f:
        f.write(f'<!-- verify: "{py}" demo.py -->\n```text\nv0 -> v2 : 10\nv0 -> v9 : 99\n```\n')
    rc = cmd_outputs(bad, None, 60)
    cases.append(("文档编造输出被判失败", rc == 1))

    # 用例 3：命令本身跑不起来 → outputs 应返回 2
    err = os.path.join(base, "err.md")
    with open(err, "w", encoding="utf-8") as f:
        f.write('<!-- verify: definitely_not_a_command_xyz -->\n```text\nx\n```\n')
    rc = cmd_outputs(err, None, 60)
    cases.append(("命令不可执行返回 2", rc == 2))

    # 用例 4：链接指向存在的文件 → links 应返回 0
    os.makedirs(os.path.join(base, "assets"), exist_ok=True)
    with open(os.path.join(base, "assets", "a.jpg"), "wb") as f:
        f.write(b"\xff\xd8\xff")
    ok_doc = os.path.join(base, "ok.md")
    with open(ok_doc, "w", encoding="utf-8") as f:
        f.write("![图](assets/a.jpg)\n")
    rc = cmd_links(ok_doc, "md")
    cases.append(("链接存在判通过", rc == 0))

    # 用例 5：链接指向不存在的文件 → links 应返回 1
    bad_doc = os.path.join(base, "broken.md")
    with open(bad_doc, "w", encoding="utf-8") as f:
        f.write("![图](assets/b.png)\n")
    rc = cmd_links(bad_doc, "md")
    cases.append(("断链被判失败", rc == 1))

    # 用例 6：外链与锚点应被跳过
    ext_doc = os.path.join(base, "ext.md")
    with open(ext_doc, "w", encoding="utf-8") as f:
        f.write("[外链](https://example.com/x) [锚点](#top)\n")
    rc = cmd_links(ext_doc, "md")
    cases.append(("外链与锚点被跳过", rc == 0))

    failed = 0
    for name, passed in cases:
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
        if not passed:
            failed += 1
    print("  --------------------------------------------------------")
    print(f"  共 {len(cases)} 例，失败 {failed} 例")

    shutil.rmtree(base, ignore_errors=True)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="交付物对账：文档 vs 真实产物")
    ap.add_argument("sub", nargs="?", choices=["outputs", "links"], help="子命令")
    ap.add_argument("target", nargs="?", help="文档路径或目录")
    ap.add_argument("--cwd", default=None, help="outputs 的运行目录（默认文档所在目录）")
    ap.add_argument("--timeout", type=float, default=120.0, help="单条命令超时秒（默认 120）")
    ap.add_argument("--ext", default="md", help="links 扫描的扩展名（默认 md）")
    ap.add_argument("--selftest", action="store_true", help="跑内置自检")
    args = ap.parse_args(argv)

    if args.selftest:
        print("reconcile selftest:")
        return selftest()

    if not args.sub or not args.target:
        print("错误：需要子命令与目标，例如 `reconcile.py links 作业 --ext md` 或 `reconcile.py outputs a.md`", file=sys.stderr)
        return 2

    if args.sub == "outputs":
        return cmd_outputs(args.target, args.cwd, args.timeout)
    return cmd_links(args.target, args.ext)


if __name__ == "__main__":
    sys.exit(main())
