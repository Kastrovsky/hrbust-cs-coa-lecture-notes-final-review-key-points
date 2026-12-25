#!/usr/bin/env bash
# shoot_stem.sh —— 截取超星作业的「题干原图」
#
# 用法：
#   bash shoot_stem.sh <getAllWork列表URL> <workId> <前缀> [输出目录]
#   bash shoot_stem.sh --dowork <doworkURL> <前缀> [输出目录]
#   bash shoot_stem.sh --probe <任何作业页URL>
#
# 输出：
#   <输出目录>/<前缀>/<前缀>_q01.png ... <前缀>_qNN.png
#   <输出目录>/<前缀>/meta.json     每题的题号与首行文本（供核对）
#
# 为什么这么做（踩过的坑，别改）：
#   1) 登录 + 跳转 + 截图必须在同一条命令里跑完——playwright-cli 的 daemon 跨调用会被回收。
#   2) run-code 的返回值一律走 base64，直接返回中文会被打成 latin1 乱码。
#   3) 截图前注入 CSS 隐藏答案区（.Py_answer/.Py_tk），否则图里直接剧透正确答案。
#   4) 批阅页直接 goto 会报「3004 无权限」，必须从列表页点进去（--dowork 模式除外）。
#
# 凭据：从 ~/.workbuddy/scripts/secret_literals.txt 的第 3 行（账号）与第 4 行（密码）读取，
#       该文件永远放在仓库之外。
set -u
export PATH="/c/Users/<user>/.workbuddy/binaries/node/versions/<ver>:$PATH"

WORKDIR="${CX_WORKDIR:-$HOME/AppData/Local/Temp/wb_chaoxing2}"
PROFILE="${CX_PROFILE:-$WORKDIR/profile}"
L="$HOME/.workbuddy/scripts/secret_literals.txt"
mkdir -p "$WORKDIR" && cd "$WORKDIR" || exit 1

ACC=$(sed -n '3p' "$L" 2>/dev/null)
PW=$(sed -n '4p' "$L" 2>/dev/null)
if [ -z "$ACC" ] || [ -z "$PW" ]; then
  echo "凭据缺失：$L 需第 3 行账号、第 4 行密码"; exit 2
fi

HIDE=".Py_answer,.Py_tk,.mark_answer,.analysis{display:none !important;}"

login_open() {
  playwright-cli open "https://passport2.chaoxing.com/login?fid=&newversion=true&refer=https%3A%2F%2Fi.chaoxing.com" \
      --persistent --profile="$PROFILE" >/dev/null 2>&1
  playwright-cli fill "#phone" "$ACC" >/dev/null 2>&1
  playwright-cli fill "#pwd"  "$PW"  >/dev/null 2>&1
}

b64extract() {  # $1=输出文件名
  grep -o 'B64:[A-Za-z0-9+/=]*' | head -1 | cut -c5- > "$1"
}

case "${1:-}" in
  --probe)
    URL="$2"; login_open
    playwright-cli run-code "async (page) => { await page.click('#loginBtn'); await page.waitForTimeout(6000);
      await page.goto('$URL'); await page.waitForTimeout(10000);
      const fr = page.frames().find(f => f.url().includes('/work/')) || page.mainFrame();
      const d = await fr.evaluate(() => ({ nq: document.querySelectorAll('.questionLi').length,
        nt: document.querySelectorAll('.TiMu').length,
        cls: [...new Set([...document.querySelectorAll('.questionLi,.TiMu,.Zy_TItle,.mark_name,.Py_answer,.Py_tk,.stem_answer')].map(e => e.className))],
        txt: document.body.innerText.replace(/\s+/g,' ').slice(0,300) }));
      return 'B64:' + Buffer.from(JSON.stringify(d),'utf8').toString('base64'); }" 2>&1 | b64extract probe.b64
    python - <<'PY'
import json, base64
b = open('probe.b64', encoding='ascii', errors='ignore').read().strip()
if not b: print('NO_B64（登录失败或页面未加载）'); raise SystemExit(1)
d = json.loads(base64.b64decode(b).decode('utf-8'))
print('questionLi =', d['nq'], '  TiMu =', d['nt'])
print('CLASSES:', ' | '.join(c for c in d['cls'] if c)[:400])
print('TEXT:', d['txt'])
PY
    ;;

  --dowork)
    URL="$2"; PREFIX="$3"; OUTDIR="${4:-shots}"
    mkdir -p "$OUTDIR/$PREFIX"; login_open
    playwright-cli run-code "async (page) => { await page.click('#loginBtn'); await page.waitForTimeout(6000);
      await page.goto('$URL'); await page.waitForTimeout(11000);
      const fr = page.frames().find(f => f.url().includes('/work/')) || page.mainFrame();
      await fr.addStyleTag({content: '$HIDE'}).catch(()=>{});
      await page.waitForTimeout(600);
      const loc = fr.locator('.questionLi'); const n = await loc.count(); const meta = [];
      for (let i = 0; i < n; i++) { const el = loc.nth(i);
        const t = (await el.innerText()).replace(/\s+/g,' ').trim().slice(0,70);
        await el.screenshot({ path: '$OUTDIR/$PREFIX/${PREFIX}_q' + String(i+1).padStart(2,'0') + '.png' });
        meta.push({ i: i+1, head: t }); }
      return 'B64:' + Buffer.from(JSON.stringify({ n, meta, url: page.url() }),'utf8').toString('base64'); }" 2>&1 | b64extract stem.b64
    python - "$OUTDIR/$PREFIX/meta.json" <<'PY'
import json, base64, sys
b = open('stem.b64', encoding='ascii', errors='ignore').read().strip()
if not b: print('NO_B64'); raise SystemExit(1)
d = json.loads(base64.b64decode(b).decode('utf-8'))
json.dump(d, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('n =', d['n'])
for m in d['meta']: print('  q%02d %s' % (m['i'], m['head'][:55]))
PY
    ;;

  *)
    LIST_URL="$1"; WID="$2"; PREFIX="$3"; OUTDIR="${4:-shots}"
    mkdir -p "$OUTDIR/$PREFIX"; login_open
    playwright-cli run-code "async (page) => { await page.click('#loginBtn'); await page.waitForTimeout(6000);
      await page.goto('$LIST_URL'); await page.waitForTimeout(9000);
      const a = await page.\$('a[href*=\"workId=$WID\"]');
      if (!a) return 'B64:' + Buffer.from(JSON.stringify({err:'NO_LINK'}),'utf8').toString('base64');
      await Promise.all([page.waitForLoadState('domcontentloaded').catch(()=>{}), a.click()]);
      await page.waitForTimeout(12000);
      await page.addStyleTag({content: '$HIDE'});
      await page.waitForTimeout(700);
      const loc = page.locator('.TiMu'); const n = await loc.count(); const meta = [];
      for (let i = 0; i < n; i++) { const el = loc.nth(i);
        const t = (await el.innerText()).replace(/\s+/g,' ').trim().slice(0,70);
        await el.screenshot({ path: '$OUTDIR/$PREFIX/${PREFIX}_q' + String(i+1).padStart(2,'0') + '.png' });
        meta.push({ i: i+1, head: t }); }
      return 'B64:' + Buffer.from(JSON.stringify({ n, meta, url: page.url() }),'utf8').toString('base64'); }" 2>&1 | b64extract stem.b64
    python - "$OUTDIR/$PREFIX/meta.json" <<'PY'
import json, base64, sys
b = open('stem.b64', encoding='ascii', errors='ignore').read().strip()
if not b: print('NO_B64'); raise SystemExit(1)
d = json.loads(base64.b64decode(b).decode('utf-8'))
if d.get('err'): print('ERR:', d['err']); raise SystemExit(1)
json.dump(d, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('n =', d['n'])
for m in d['meta']: print('  q%02d %s' % (m['i'], m['head'][:55]))
PY
    ;;
esac
