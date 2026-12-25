#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_secrets.py —— 推送前凭据闸门的扫描器（纯标准库，不需要装包）。

它只回答一个问题：**这批要上传的内容里，有没有账号、口令、手机号、令牌、私钥**。

三条设计原则
    1. 宁可误拦，不可漏放：命中就退出码 1，由人判断是不是误报。
    2. 报告一律打码，绝不全量回显——检查动作本身不能变成新的泄漏点。
    3. 真实账号口令不写进脚本（脚本会随仓库走），只从仓库外的清单文件逐字比对。

用法
    python check_secrets.py --staged            # 暂存区（pre-commit 钩子用这个）
    python check_secrets.py --worktree          # 工作区已跟踪文件
    python check_secrets.py --history           # 全部提交历史 + 暂存区 + 未推送（pre-push 用这个）
    python check_secrets.py --all               # 连 .gitignore 里的文件一起扫（容易误报，见 references）
    python check_secrets.py 路径...             # 只扫指定文件
    python check_secrets.py --selftest          # 自检（假凭据，不落真实值）

退出码：0 干净；1 命中疑似凭据；2 环境/用法错误。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

# 逐字清单：真实账号口令放在仓库之外，一行一个。可被 --literals 覆盖。
DEFAULT_LITERALS = os.path.join(os.path.expanduser("~"), ".workbuddy", "scripts",
                                "secret_literals.txt")

# 通用模式：命中即拦。全部用字符类拆写，避免脚本自己被自己命中。
PATTERNS = [
    ("手机号", re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)")),
    ("口令赋值", re.compile(
        r"(?i)(?:passw[o0]rd|passwd|pwd|\u5bc6\u7801|\u53e3\u4ee4|secret|token|api[_-]?key)"
        r"\s*[:：=]\s*(?P<v>[^\s'\"`，。；）)]{4,})")),
    ("私钥块", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("GitHub 令牌", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("类 OpenAI 密钥", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("AWS 访问键", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("URL 鉴权参数", re.compile(
        r"[?&](?:enc|token|access_token|auth|sign|ticket|key)=[A-Za-z0-9%_\-]{8,}")),
]

# 说明性文字白名单：讲"密码怎么处理"不叫漏，真口令才叫漏。
ALLOW = re.compile(
    r"(密码(?:框|错误|长度|含|泄漏|闸门|处理)|输入密码|placeholder|your[-_]?password|"
    r"<password>|打码|脱敏|示例值|fake|dummy|xxxx)")

BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf",
              ".zip", ".gz", ".7z", ".rar", ".ppt", ".pptx", ".docx", ".xlsx",
              ".mp3", ".mp4", ".woff", ".woff2", ".ttf", ".exe", ".dll"}
SKIP_PATH = re.compile(r"(^|[\\/])(\.git|node_modules|__pycache__|\.venv)[\\/]")
# 提交元数据行不参与判定：40 位哈希、commit 行、index 行
META_LINE = re.compile(r"^(commit [0-9a-f]{7,40}|index [0-9a-f]{7,}\.\.[0-9a-f]{7,}|"
                       r"Author:|Date:|diff --git )")


def mask(s):
    """打码：留首 3 位与末 4 位，中间用 * 填。短串只留末位。"""
    s = str(s)
    if len(s) <= 7:
        return "*" * (len(s) - 1) + s[-1:]
    return s[:3] + "*" * (len(s) - 7) + s[-4:]


def load_literals(path):
    """读逐字清单，返回非空非注释行列表。文件不存在不报错（只靠通用模式）。"""
    if not path or not os.path.isfile(path):
        return []
    out = []
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    out.append(line)
    except OSError:
        return []
    return out


def scan_text(text, where, literals):
    """扫一段文本，返回 [(位置, 规则名, 打码证据)]。"""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if META_LINE.match(line):
            continue
        if ALLOW.search(line):
            continue
        for name, pat in PATTERNS:
            m = pat.search(line)
            if m:
                v = m.group("v") if "v" in pat.groupindex else m.group(0)
                hits.append((where, lineno, name, mask(v)))
                break
        else:
            for lit in literals:
                if lit and lit in line:
                    hits.append((where, lineno, "逐字清单", mask(lit)))
                    break
    return hits


def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in BINARY_EXT:
        return None
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "ignore")
    except OSError:
        return None


def git(args, cwd=None):
    """跑 git，返回 stdout；失败返回空串（由调用方决定是否算错）。"""
    exe = shutil.which("git") or "git"
    try:
        p = subprocess.run([exe] + args, cwd=cwd, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, check=False)
        return p.stdout.decode("utf-8", "ignore")
    except OSError:
        return ""


def repo_root():
    out = git(["rev-parse", "--show-toplevel"]).strip()
    return out or os.getcwd()


def staged_files(root):
    return [x for x in git(["diff", "--cached", "--name-only", "--diff-filter=ACM"],
                           cwd=root).splitlines() if x.strip()]


def tracked_files(root):
    return [x for x in git(["ls-files"], cwd=root).splitlines() if x.strip()]


def walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in
                       (".git", "node_modules", "__pycache__", ".venv")]
        for fn in filenames:
            yield os.path.relpath(os.path.join(dirpath, fn), root)


def run_scan(args, literals):
    root = repo_root()
    hits = []
    if args.files:
        for p in args.files:
            txt = read_file(p)
            if txt is not None:
                hits += scan_text(txt, p, literals)
    if args.staged:
        for rel in staged_files(root):
            if SKIP_PATH.search(rel):
                continue
            txt = git(["show", ":" + rel], cwd=root)  # 看暂存版本，不看磁盘版本
            if txt:
                hits += scan_text(txt, "staged:" + rel, literals)
    if args.worktree:
        for rel in tracked_files(root):
            if SKIP_PATH.search(rel):
                continue
            txt = read_file(os.path.join(root, rel))
            if txt is not None:
                hits += scan_text(txt, rel, literals)
    if args.history:
        patch = git(["log", "--all", "--pretty=format:--LOGSEP--", "-p"], cwd=root)
        for chunk in patch.split("--LOGSEP--"):
            if chunk.strip():
                hits += scan_text(chunk, "history", literals)
        for rel in staged_files(root):
            txt = git(["show", ":" + rel], cwd=root)
            if txt:
                hits += scan_text(txt, "staged:" + rel, literals)
    if args.all:
        for rel in walk_files(root):
            if SKIP_PATH.search(rel):
                continue
            txt = read_file(os.path.join(root, rel))
            if txt is not None:
                hits += scan_text(txt, rel, literals)
    return root, hits


def report(hits, literals_path):
    if not hits:
        print("凭据闸门：0 命中，可上传。")
        if not literals_path or not os.path.isfile(literals_path):
            print("提示：未找到逐字清单 %s，本次只跑了通用模式。" % literals_path)
        return 0
    print("凭据闸门：发现 %d 处疑似凭据（已打码）——" % len(hits))
    for where, lineno, name, evidence in hits[:80]:
        print("  [%s] %s:%s  %s" % (name, where, lineno, evidence))
    if len(hits) > 80:
        print("  …… 另有 %d 处未列出" % (len(hits) - 80))
    print("处置：确认是真凭据 → 移出文件并改写历史；确属误报 → 加到 references/false-positives.md。")
    return 1


def selftest():
    """用假样本验证：干净的不报、真凭据必报、报告不含明文。"""
    tmp = tempfile.mkdtemp(dir=(os.path.join(tempfile.gettempdir(), "wb-tmp")
                                if os.path.isdir(os.path.join(tempfile.gettempdir(), "wb-tmp")) else None))
    fake = ["138" + "0000" + "1234", "ghp_" + "A" * 24, "sk-" + "B" * 24,
            "AKIA" + "C" * 16, "password" + " = " + "Pa55w0rd!"]
    cases = [
        ("干净的 Markdown 正文，讲清了密码怎么处理但没有真口令。", 0),
        ("登录用 %s 即可。" % fake[0], 1),
        ("token 用 %s。" % fake[1], 1),
        ("密钥 %s 不要外传。" % fake[2], 1),
        ("AWS 键 %s 已轮换。" % fake[3], 1),
        (fake[4], 1),
        ("学号（示例）属于个人标识，由逐字清单负责。", 0),
    ]
    bad = 0
    for i, (text, want) in enumerate(cases, 1):
        got = 1 if scan_text(text, "selftest", []) else 0
        flag = "PASS" if got == want else "FAIL"
        if got != want:
            bad += 1
        print("  %s  例%d 期望命中=%d 实际=%d" % (flag, i, want, got))
    # 打码不得含明文
    hits = scan_text("手机号 %s" % fake[0], "selftest", [])
    leak = bool(hits) and fake[0] in hits[0][3]
    print("  %s  打码不复现明文" % ("FAIL" if leak else "PASS"))
    if leak:
        bad += 1
    # 逐字清单能命中
    lit_file = os.path.join(tmp, "literals.txt")
    with open(lit_file, "w", encoding="utf-8") as fh:
        fh.write(fake[0] + "\n")
    got = 1 if scan_text("账号 %s" % fake[0], "selftest", load_literals(lit_file)) else 0
    print("  %s  逐字清单命中" % ("PASS" if got == 1 else "FAIL"))
    if got != 1:
        bad += 1
    shutil.rmtree(tmp, ignore_errors=True)
    print("共 %d 例，失败 %d 例" % (len(cases) + 2, bad))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description="推送前凭据闸门扫描器")
    ap.add_argument("files", nargs="*", help="只扫这些文件")
    ap.add_argument("--staged", action="store_true", help="扫暂存区（pre-commit）")
    ap.add_argument("--worktree", action="store_true", help="扫工作区已跟踪文件")
    ap.add_argument("--history", action="store_true", help="扫全历史 + 暂存区（pre-push，按入库面）")
    ap.add_argument("--all", action="store_true", help="连被 gitignore 的文件一起扫（易误报）")
    ap.add_argument("--literals", default=DEFAULT_LITERALS, help="逐字清单路径（仓库外）")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if not (args.files or args.staged or args.worktree or args.history or args.all):
        args.staged = True  # 缺省当钩子用

    literals = load_literals(args.literals)
    root, hits = run_scan(args, literals)
    print("仓库：%s   逐字清单：%d 条" % (root, len(literals)))
    return report(hits, args.literals)


if __name__ == "__main__":
    sys.exit(main())
