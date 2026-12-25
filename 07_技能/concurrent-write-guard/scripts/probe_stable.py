#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多会话并发写防护：文件稳定性探针。

用途
    怀疑另一个窗口/会话正在改同一批文件时，用它判断"现在能不能动笔"。
    做法是每 interval 秒算一次每个文件的 sha1，连续 rounds 轮不变才算收敛。

参数
    paths          要探测的文件或目录（目录会展开成其下所有文件）。
    --interval     两轮之间的间隔秒数，默认 3。
    --rounds       轮数，默认 5（即默认观察约 12 秒）。最小值 2。
    --timeout      总等待上限秒数，默认 60；超时按"仍在变"处理。

退出码
    0  全部文件已收敛，可以动笔。
    1  仍有文件在变，停手等待或换个时间。
    2  路径不存在或参数非法（先确认路径）。

输出
    每个文件一行：状态 + 短哈希 + 路径。最后一行给结论。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time


def sha1_of(path: str) -> str:
    """算单个文件的 sha1；读不到（被锁）时返回 'ERR' 而不是抛异常。"""
    h = hashlib.sha1()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()[:10]
    except OSError:
        return "ERR"


def expand(paths: list[str]) -> list[str]:
    """把目录展开成其下的普通文件列表；保持路径去重与排序。"""
    out: list[str] = []
    for p in paths:
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for name in files:
                    out.append(os.path.join(root, name))
        else:
            out.append(p)
    seen: set[str] = set()
    uniq: list[str] = []
    for p in out:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            uniq.append(ap)
    return uniq


def probe(files: list[str], interval: float, rounds: int, timeout: float) -> tuple[bool, dict[str, tuple[str, str]]]:
    """轮询 sha1，返回 (是否收敛, {文件: (首轮哈希, 末轮哈希)})。"""
    first = {f: sha1_of(f) for f in files}
    last = dict(first)
    changed: dict[str, bool] = {f: False for f in files}
    deadline = time.time() + timeout
    stable_streak = 0

    for i in range(1, rounds):
        if time.time() + interval > deadline:
            print(f"  [提示] 已达 --timeout {timeout}s，提前结束观察")
            break
        time.sleep(interval)
        cur = {f: sha1_of(f) for f in files}
        round_changed = [f for f in files if cur[f] != last[f]]
        stable_streak = 0 if round_changed else stable_streak + 1
        for f in round_changed:
            changed[f] = True
        last = cur
        print(f"  第 {i + 1} 轮：变化 {len(round_changed)} 个，连续稳定 {stable_streak} 轮")

    # 文件在最后一轮之后是否还等于首轮，用来区分"变过但已稳"与"一直在变"
    ok = not any(changed.values())
    return ok, {f: (first[f], last[f]) for f in files}


def selftest() -> int:
    """自检：不动真实文件，用临时目录造三种场景各验一次。"""
    import tempfile

    tmp_root = os.path.join(tempfile.gettempdir(), "wb-tmp")
    os.makedirs(tmp_root, exist_ok=True)
    base = tempfile.mkdtemp(dir=tmp_root, prefix="probe_selftest_")
    cases = []

    # 用例 1：完全不动的文件 → 应判收敛
    quiet = os.path.join(base, "quiet.md")
    with open(quiet, "w", encoding="utf-8") as f:
        f.write("v1\n")
    ok, _ = probe([quiet], 0.05, 3, 10)
    cases.append(("静止文件判收敛", ok is True))

    # 用例 2：探测期间被另一线程持续改写 → 应判未收敛（模拟并发会话）
    import threading

    busy = os.path.join(base, "busy.md")
    with open(busy, "w", encoding="utf-8") as f:
        f.write("v0\n")
    stop = threading.Event()

    def _writer() -> None:
        """后台线程：每 30ms 改写一次 busy.md，模拟另一进程在写。"""
        i = 1
        while not stop.is_set():
            with open(busy, "w", encoding="utf-8") as fh:
                fh.write(f"v{i}\n")
            i += 1
            time.sleep(0.03)

    th = threading.Thread(target=_writer, daemon=True)
    th.start()
    ok_busy, _ = probe([busy], 0.05, 3, 10)
    stop.set()
    th.join(timeout=1)
    cases.append(("被持续改写时判未收敛", ok_busy is False))

    # 用例 3：目录展开应包含其中的文件
    sub = os.path.join(base, "sub")
    os.makedirs(sub, exist_ok=True)
    with open(os.path.join(sub, "a.md"), "w", encoding="utf-8") as f:
        f.write("a\n")
    files = expand([sub])
    cases.append(("目录展开含子文件", any(f.endswith("a.md") for f in files)))

    # 用例 4：不存在的路径应被识别（由 main 判退出码 2，这里只验 os.path.exists 为假）
    cases.append(("不存在路径可被识别", os.path.exists(os.path.join(base, "nope.md")) is False))

    # 用例 5：读不到的文件返回 ERR 而不是抛异常
    cases.append(("异常读取返回 ERR", sha1_of(os.path.join(base, "nope.md")) == "ERR"))

    failed = 0
    for name, passed in cases:
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
        if not passed:
            failed += 1
    print(f"  --------------------------------------------------------")
    print(f"  共 {len(cases)} 例，失败 {failed} 例")

    # 清理本次自检产物
    import shutil

    shutil.rmtree(base, ignore_errors=True)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="多会话并发写防护：文件稳定性探针")
    ap.add_argument("paths", nargs="*", help="要探测的文件或目录")
    ap.add_argument("--interval", type=float, default=3.0, help="轮询间隔秒（默认 3）")
    ap.add_argument("--rounds", type=int, default=5, help="轮数（默认 5，最小 2）")
    ap.add_argument("--timeout", type=float, default=60.0, help="总等待上限秒（默认 60）")
    ap.add_argument("--selftest", action="store_true", help="跑内置自检，不需要传路径")
    args = ap.parse_args(argv)

    if args.selftest:
        print("probe_stable selftest:")
        return selftest()

    if not args.paths:
        print("错误：至少给一个文件或目录路径（或用 --selftest）", file=sys.stderr)
        return 2

    rounds = max(2, args.rounds)
    missing = [p for p in args.paths if not os.path.exists(p)]
    if missing:
        for p in missing:
            print(f"错误：路径不存在 -> {p}", file=sys.stderr)
        return 2

    files = expand(args.paths)
    if not files:
        print("错误：给定路径下没有文件", file=sys.stderr)
        return 2

    print(f"探针：{len(files)} 个文件，间隔 {args.interval}s × {rounds} 轮（上限 {args.timeout}s）")
    ok, hashes = probe(files, args.interval, rounds, args.timeout)

    for f in files:
        first, last = hashes[f]
        tag = "稳定" if first == last else "已变"
        print(f"  {tag}  {first}->{last}  {f}")

    if ok:
        print("结论：全部收敛，可以动笔。")
        return 0

    print("结论：观测期内有文件被改写 —— 停手，等对方写完或换时间再动。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
