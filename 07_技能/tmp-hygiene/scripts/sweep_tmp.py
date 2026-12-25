#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫任务临时产物：默认只出清单，--apply 才真删。

用法：
    python sweep_tmp.py                      # dry-run，扫当前目录所在项目
    python sweep_tmp.py --root D:/某项目      # 指定项目根
    python sweep_tmp.py --apply              # 真删，并把清单落到 .workbuddy/sweep-report-*.txt
    python sweep_tmp.py --keep draw_         # 临时排除名字含该串的条目
    python sweep_tmp.py --list-rules         # 只打印规则

为什么要有这个脚本：
    删临时文件本身是 `rm` 一行的事，难的是"删对"——漏删（只清了项目内、
    忘了 /tmp 下编译的 exe）和误删（把应用运行时文件、用户记忆当垃圾）都发生过。
    所以这里把判定写成显式规则，并且默认不动手，先让人把清单读一遍。
"""

import argparse
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

# ---- 硬黑名单：路径中任一目录名命中即跳过，且在报告里说明原因 ----
# 只比对"目录名"而不是子串，否则 workbuddy-skills 会被 skills 误伤
BLOCK_NAMES = {
    ".git": "版本库，不可逆",
    "node_modules": "依赖，重装代价高",
    "memory": "用户记忆，跨会话语义",
    "projects": "会话记录与产物索引",
    "blobs": "产物二进制",
    "artifact-index": "产物索引",
    "changes-detail": "变更明细",
    "changes-index": "变更索引",
    "skills": "技能实体",
    "Desktop": "个人目录",
    "Downloads": "个人目录",
    "Documents": "个人目录",
}

# 存档/备份区：哪怕是编译产物也不动——备份的意义就是"别碰"
ARCHIVE_HINTS = ("备份", "backup", "_bak", "原版")

# .workbuddy 下只有 tmp 子目录可以当垃圾，其余全是项目数据
WORKBUDDY_DATA = ".workbuddy"

BUILD_EXT = {".o", ".obj", ".exe", ".pyc", ".out"}
TMP_PATTERNS = ("*.tmp", "~$*")

COMMON_TMP = Path("D:/workbuddy-envs/tmp")     # 自建的公共临时区
SKILLS_DIR = Path("D:/workbuddy-skills")       # 技能实体，只清 __pycache__
# 注意：不能用 Path("/tmp")——Windows 下那等于"当前盘根 \tmp"，而 Git Bash 的
# /tmp 实际映射到系统临时目录。必须用 tempfile 取真实路径。
LEGACY_TMP = Path(tempfile.gettempdir())

# 应用运行时文件是 UUID 命名（xxxxxxxx-xxxx-...），正在被写，绝不能碰。
# 只有"人起的名字"才算我的遗留产物。
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-")


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0
    return "%.1f GB" % n


def size_of(path):
    """文件返回字节数；目录递归累加。读不了的条目按 0 计，不抛异常。"""
    try:
        if path.is_file():
            return path.stat().st_size
        total = 0
        for p in path.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                pass
        return total
    except OSError:
        return 0


def blocked(path, root):
    """判断路径是否踩到黑名单。返回原因字符串，没踩返回 None。"""
    try:
        parts = path.resolve().parts
    except OSError:
        parts = path.parts
    for name in parts:
        if name in BLOCK_NAMES:
            return BLOCK_NAMES[name]
        for hint in ARCHIVE_HINTS:
            if hint in name:
                return "存档/备份区（%s），不碰" % hint
    # 顶层下划线目录是工作区，用途得人确认——真题切片、扩展素材都放这里
    try:
        rel = path.resolve().relative_to(root.resolve())
        if rel.parts and rel.parts[0].startswith("_") and rel.parts[0] not in (WORKBUDDY_DATA,):
            return "下划线开头的工作目录，用途待确认"
    except (ValueError, OSError):
        pass
    # .workbuddy 只允许 tmp 子目录
    for i, name in enumerate(parts):
        if name == WORKBUDDY_DATA:
            rest = parts[i + 1 :]
            if not rest or rest[0] != "tmp":
                return ".workbuddy 下非 tmp（项目数据，不是垃圾）"
    return None


def guard_root(root):
    """拦掉危险的 --root：驱动器根、用户主目录、个人目录本身。"""
    try:
        rp = root.resolve()
    except OSError:
        return None
    bad = {Path(rp.anchor), Path.home()}
    for sub in ("Desktop", "Downloads", "Documents"):
        bad.add(Path.home() / sub)
    if rp in bad:
        return "拒绝扫描 %s：这是盘根/主目录/个人目录，不在清理范围" % rp
    return None


def iter_targets(root):
    """按类别产出 (kind, path)。只扫登记过的位置，不做全盘遍历。"""
    # A 项目临时区：整棵删
    tmp_dir = root / WORKBUDDY_DATA / "tmp"
    if tmp_dir.is_dir():
        for p in tmp_dir.iterdir():
            if p.name != ".keep":
                yield "临时区", p

    # B 解释器缓存
    for p in root.rglob("__pycache__"):
        if p.is_dir():
            yield "缓存", p

    # C 编译产物 / F 临时文件
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() in BUILD_EXT:
            yield "编译产物", p
        elif any(p.match(pat) for pat in TMP_PATTERNS):
            yield "临时文件", p

    # D 我的公共临时区
    if COMMON_TMP.is_dir():
        for p in COMMON_TMP.iterdir():
            if p.name != ".keep":
                yield "公共临时区", p

    # E 技能目录只清缓存
    if SKILLS_DIR.is_dir():
        for p in SKILLS_DIR.rglob("__pycache__"):
            if p.is_dir():
                yield "技能缓存", p

    # G /tmp 下"我具名"的遗留产物。UUID 命名的运行时文件一律跳过——
    # 那是应用正在写的，不是垃圾；只有人起名的 t76.exe 这类才算漏网的。
    if LEGACY_TMP.is_dir():
        try:
            for p in LEGACY_TMP.iterdir():
                if (
                    p.is_file()
                    and p.suffix.lower() in BUILD_EXT
                    and not UUID_RE.match(p.name)
                ):
                    yield "遗留散落", p
        except OSError:
            pass


def collect(root, keep):
    """收集待删项，按类别聚合。同一路径只记一次（嵌套会重复）。"""
    found = {}
    skipped = []
    for kind, path in iter_targets(root):
        key = str(path)
        if key in found:
            continue
        reason = blocked(path, root)
        if reason:
            skipped.append((path, reason))
            continue
        if keep and any(k in path.name for k in keep):
            continue
        found[key] = (kind, path, size_of(path))
    return found, skipped


def show(found, skipped, root, apply_mode):
    if not found:
        print("扫描根：%s" % root)
        print("结论：无可删项，收尾干净。")
    else:
        groups = {}
        for kind, path, size in found.values():
            groups.setdefault(kind, []).append((path, size))

        print("扫描根：%s" % root)
        print("-" * 62)
        total = 0
        for kind in ("临时区", "公共临时区", "遗留散落", "缓存", "技能缓存", "编译产物", "临时文件"):
            items = groups.get(kind)
            if not items:
                continue
            sub = sum(s for _, s in items)
            total += sub
            print("【%s】%d 项  %s" % (kind, len(items), human(sub)))
            for path, size in sorted(items, key=lambda x: -x[1]):
                try:
                    shown = path.relative_to(root)
                except ValueError:
                    shown = path
                print("    %-58s %s" % (str(shown)[-58:], human(size)))
        print("-" * 62)
        print("合计 %d 项，%s" % (len(found), human(total)))

    if skipped:
        print("已跳过 %d 项（黑名单保护）：" % len(skipped))
        for path, reason in skipped[:5]:
            print("    %s  ← %s" % (path.name, reason))
        if len(skipped) > 5:
            print("    …其余 %d 项同理" % (len(skipped) - 5))

    if not apply_mode:
        print("dry-run：未删除任何东西。确认清单无误后加 --apply 执行。")
    return total if found else 0


def do_delete(found, root):
    ok, fail = 0, []
    for kind, path, _size in found.values():
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
            ok += 1
        except OSError as exc:
            fail.append((path, str(exc)))
    return ok, fail


def write_report(found, root, deleted, failed):
    """把清单落到项目 .workbuddy 下（不是 tmp，免得被自己删掉）。"""
    try:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = root / WORKBUDDY_DATA / ("sweep-report-%s.txt" % stamp)
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = ["临时产物清理报告 %s" % stamp, "扫描根：%s" % root, ""]
        for kind, path, size in found.values():
            lines.append("[%s] %s  (%s)" % (kind, path, human(size)))
        lines += ["", "已删 %d 项，失败 %d 项" % (deleted, len(failed))]
        for path, err in failed:
            lines.append("失败：%s  %s" % (path, err))
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return out
    except OSError:
        return None


def rules():
    print("可删：项目 .workbuddy/tmp、公共临时区、__pycache__、编译产物（%s）、*.tmp/~$*"
          % " ".join(sorted(BUILD_EXT)))
    print("      /tmp 下「人起名」的编译产物（UUID 命名的运行时文件跳过）")
    print("不碰：")
    for name, why in sorted(BLOCK_NAMES.items()):
        print("    %-16s %s" % (name, why))
    print("    %-16s %s" % (".workbuddy/*", "除 tmp 外的项目数据（记忆/会话/索引）"))
    print("    %-16s %s" % ("*备份*/*原版*", "存档区，连编译产物也不动"))
    print("    %-16s %s" % ("_ 开头顶层", "工作区，用途得人确认"))
    print("判据：删了能不能不看它就重新生成？能→可删；要问人→不删；不是我的→不碰。")


def main():
    ap = argparse.ArgumentParser(description="任务临时产物扫描与清理")
    ap.add_argument("--root", default=os.getcwd(), help="项目根，默认当前目录")
    ap.add_argument("--apply", action="store_true", help="真删（默认只出清单）")
    ap.add_argument("--keep", action="append", default=[], help="名字含该串的跳过，可多次")
    ap.add_argument("--list-rules", action="store_true", help="只打印规则")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    if args.list_rules:
        rules()
        return 0

    root = Path(args.root).resolve()
    if not root.is_dir():
        print("目录不存在：%s" % root)
        return 1
    err = guard_root(root)
    if err:
        print(err)
        return 1

    found, skipped = collect(root, args.keep)
    size = show(found, skipped, root, args.apply)

    if args.apply and found:
        print("-" * 62)
        ok, failed = do_delete(found, root)
        report = write_report(found, root, ok, failed)
        print("已删除 %d 项，释放约 %s" % (ok, human(size)))
        if failed:
            print("失败 %d 项：" % len(failed))
            for path, msg in failed[:5]:
                print("    %s  %s" % (path, msg))
        if report:
            print("清单已存档：%s" % report)
        print("请复跑一次 dry-run 确认输出为「无可删项」。")
        return 0 if not failed else 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
