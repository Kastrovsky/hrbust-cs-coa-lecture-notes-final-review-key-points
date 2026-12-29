#!/usr/bin/env bash
# 递归编译工程内所有 .c 文件，统计失败数（C 课程核验用）。
# 用法：bash check_compile.sh <工程根目录>
# 默认从当前目录开始。
set -u
ROOT="${1:-.}"
TOTAL=0
FAIL=0
for f in $(find "$ROOT" -name '*.c' -not -path '*/备份_原始代码/*' | sort); do
  TOTAL=$((TOTAL+1))
  if gcc -Wall -Wextra -std=c11 -o /tmp/_cschk_out "$f" 2>/tmp/_cschk_err; then
    echo "[OK]   $f"
  else
    FAIL=$((FAIL+1))
    echo "[FAIL] $f"
    sed 's/^/        /' /tmp/_cschk_err
  fi
done
echo ""
echo "===== 编译汇总 ====="
echo "总文件数: $TOTAL"
echo "失败数:   $FAIL"
if [ "$FAIL" -ne 0 ]; then
  exit 1
fi
exit 0
