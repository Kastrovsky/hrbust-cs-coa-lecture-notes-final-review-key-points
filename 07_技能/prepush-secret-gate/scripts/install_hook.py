#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""install_hook.py —— 把凭据闸门装进某个 git 仓库的钩子（幂等，可卸载）。

为什么需要它：`.git/hooks/` **不随仓库分发**，换机 clone 或新建仓库都要重装一遍；
靠"我记得装过"必然漏。这个脚本把安装变成一条命令。

用法
    python install_hook.py                      # 给当前仓库装 pre-commit + pre-push
    python install_hook.py --repo D:/文件/大二/数电
    python install_hook.py --hooks pre-commit   # 只装一个
    python install_hook.py --python <解释器路径> # 指定跑钩子的 python（默认当前解释器）
    python install_hook.py --force              # 覆盖非本脚本生成的同名钩子（先备份）
    python install_hook.py --status             # 只看装没装
    python install_hook.py --remove             # 卸载（只删带本脚本标记的钩子）

设计：**fail-closed**。找不到扫描器、找不到解释器、扫描器退出码非 0，一律拒绝提交/推送。
"""
import argparse
import os
import shutil
import stat
import sys
import time

MARKER = "# managed-by: prepush-secret-gate"
HERE = os.path.dirname(os.path.abspath(__file__))
SCANNER = os.path.join(HERE, "check_secrets.py")

# 每个钩子跑哪种扫描：pre-commit 看暂存区；pre-push 必须按「入库面」跑全历史
HOOK_ARGS = {
    "pre-commit": "--staged",
    "pre-push": "--history",
}


def hook_body(python_exe, scanner, scan_arg, hook_name):
    """生成钩子脚本正文。用 bash，Windows 下由 git 自带的 sh 执行。"""
    return """#!/bin/sh
{marker}
# 凭据闸门（{hook}）：命中即拒绝，宁可误拦不可漏放。误报处置见
# D:/workbuddy-skills/prepush-secret-gate/references/false-positives.md
PY="{py}"
SCANNER="{sc}"
if [ ! -f "$SCANNER" ]; then
    echo "凭据闸门：找不到扫描器 $SCANNER —— 拒绝继续（fail-closed）" >&2
    echo "修法：python D:/workbuddy-skills/prepush-secret-gate/scripts/install_hook.py --force" >&2
    exit 1
fi
if [ ! -x "$PY" ] && ! command -v "$PY" >/dev/null 2>&1; then
    echo "凭据闸门：找不到 python（$PY）—— 拒绝继续（fail-closed）" >&2
    exit 1
fi
"$PY" "$SCANNER" {arg}
rc=$?
if [ $rc -ne 0 ]; then
    echo "" >&2
    echo "提交/推送被凭据闸门拦下（rc=$rc）。确认是误报可 git {hook} --no-verify 旁路。" >&2
    exit $rc
fi
exit 0
""".format(marker=MARKER, hook=hook_name, py=python_exe.replace("\\", "/"),
           sc=scanner.replace("\\", "/"), arg=scan_arg)


def hooks_dir(repo):
    out = os.path.join(repo, ".git", "hooks")
    if os.path.isfile(os.path.join(repo, ".git")):
        # worktree：.git 是文件，指向真实目录
        try:
            with open(os.path.join(repo, ".git"), "r", encoding="utf-8") as fh:
                line = fh.read().strip()
            if line.startswith("gitdir:"):
                real = line.split(":", 1)[1].strip()
                out = os.path.join(repo, real, "hooks")
        except OSError:
            pass
    return out


def is_ours(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return MARKER in fh.read(400)
    except OSError:
        return False


def install(repo, hook_name, python_exe, force):
    hd = hooks_dir(repo)
    if not os.path.isdir(hd):
        print("失败：%s 不存在，先确认这是 git 仓库根目录" % hd)
        return 1
    target = os.path.join(hd, hook_name)
    if os.path.exists(target) and not is_ours(target):
        if not force:
            print("跳过 %s：已存在其他钩子（加 --force 覆盖，旧文件会备份）" % hook_name)
            return 0
        bak = target + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(target, bak)
        print("已备份旧钩子 → %s" % os.path.basename(bak))
    body = hook_body(python_exe, SCANNER, HOOK_ARGS[hook_name], hook_name)
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print("已安装 %s → %s" % (hook_name, target))
    return 0


def status(repo):
    hd = hooks_dir(repo)
    for name in HOOK_ARGS:
        p = os.path.join(hd, name)
        if not os.path.exists(p):
            print("  %-11s 未安装" % name)
        elif is_ours(p):
            print("  %-11s 已装（本工具）" % name)
        else:
            print("  %-11s 已装（其他工具，非本闸门）" % name)
    return 0


def remove(repo):
    hd = hooks_dir(repo)
    for name in HOOK_ARGS:
        p = os.path.join(hd, name)
        if os.path.exists(p) and is_ours(p):
            os.remove(p)
            print("已卸载 %s" % name)
    return 0


def main():
    ap = argparse.ArgumentParser(description="安装凭据闸门 git 钩子")
    ap.add_argument("--repo", default=".", help="仓库根目录（默认当前目录）")
    ap.add_argument("--hooks", default="pre-commit,pre-push")
    ap.add_argument("--python", dest="python_exe", default=sys.executable)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--remove", action="store_true")
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    if not os.path.isfile(SCANNER):
        print("失败：扫描器不见了 %s" % SCANNER)
        return 1
    if args.status:
        return status(repo)
    if args.remove:
        return remove(repo)
    rc = 0
    for name in [h.strip() for h in args.hooks.split(",") if h.strip()]:
        if name not in HOOK_ARGS:
            print("跳过未知钩子 %s（只支持 %s）" % (name, "/".join(HOOK_ARGS)))
            continue
        rc |= install(repo, name, args.python_exe, args.force)
    return rc


if __name__ == "__main__":
    sys.exit(main())
