---
name: exam-paper-docx
description: 把整理好的试题（Markdown 或结构化数据）排成 A4 可打印的卷面 docx 与配套答案册，并逐项校验答案没剧透、题干没截断、表格没少、页宽是 A4、选项没被拆得难看。触发场景：「制作卷子 Word 文件」「把这些题排成可打印的试卷」「出一份 A4 练习卷」「答案单独出一册」「打印出来发现孤页/答案混进卷面」「试卷排版自检」。核心是卷面与答案册同源生成、再用脚本对账——不靠翻页肉眼看，因为这类错法在 Word 里全都看不出来（`**加粗**` 原样显示成四个星号、表格少一个、页宽是 Letter 而不是 A4）。不适用于：docx 内容美化改写、从真题里挑题组卷（那是 exam-review-kit）、纯 Markdown 排版审计（那是 md-render-audit）。
agent_created: true
---

# 可打印试卷 docx：卷面 + 答案册 + 八项对账

## 这个技能解决什么

一份卷子要同时满足四件事，手改一套可以，改五套必错：

1. **卷面不能剧透**——解析段落漏一行进卷面，考场上就白考了；
2. **答案册要逐题对齐**——题号错位比没答案更糟；
3. **分页不能浪费纸**——每个大题都强制分页，一页只印两行；
4. **选项不能拆得难看**——四个短选项被拆成四行，看着像大题。

这四件事在 Word 里**全都看不出来**：翻页看着挺正常，打出来才发现第 3 页只有一行、
`**原文照录自卷01**` 印成了四个星号、答案册第 2 套的答案串到了第 3 套。

所以本技能的立场：**卷面与答案册由同一份 spec 生成，再用脚本逐项对账**，不靠肉眼。

## 何时用 / 何时不用

用：
- 用户说「制作卷子 Word 文件」「排成可打印的试卷」「出 A4 练习卷」，且仓库里已有 md 卷子
- 要**答案与卷面分离**（卷面零答案、答案册含解析）
- 打印件出了问题要查：孤页、答案混进卷面、表格缺失、字号被改小
- 邮件里那种带 `<仓库路径>` `<套数>` 占位符的「制作卷子Word文件」通用模板，实例化之后落到这里

不用：
- **从真题里挑题组卷**——那是 `exam-review-kit`（本技能只管"已经选好题之后怎么排"）
- docx 内容美化、公文合同、报告排版——`workbuddy-office-routing` → `workbuddy-docx`
- 只查 Markdown 能不能渲染——`md-render-audit`
- 纯讲义/笔记的 md 排版——`handwritten-study-notes`

## 产物铁律（四条）

| # | 规则 | 判据 |
|---|---|---|
| 1 | **卷面与答案册同源** | 同一份 spec 出两个 docx，题号、题干、分值必然一致；不允许手工维护两份 |
| 2 | **卷面零答案** | `audit_paper_docx.py --kind paper` 第 3 项 PASS（解析片段一条都不出现在卷面里） |
| 3 | **A4 + 页脚页码域** | 第 6 项 PASS。页宽是 Letter 也能打印，但边距全错、装订孔位置不对 |
| 4 | **Word 里不能有 Markdown 残渣** | 第 8 项 PASS。`**` `##` `|---` 在 Word 里不渲染，就是一堆符号 |

## 五步流程

1. **备 spec**：从仓库的 md 卷子里抽出结构化数据，写成 `spec.json`（结构见 `scripts/build_paper_docx.py` 头部注释）。
   **分值必须先在 spec 里算平**——`total_score` 与实际加总不符，生成器直接拒排，这是有意的：
   分值不平的卷子排出来只是把错误延后。

2. **生成**：
   ```bash
   python scripts/build_paper_docx.py --spec 卷01.json --out 打印卷/
   ```
   产出 `<标题>_卷面.docx`、`<标题>_答案册.docx`、`<标题>_expect.json`（期望值，给下一步对账用）。

3. **对账（硬闸门）**：
   ```bash
   python scripts/audit_paper_docx.py --docx "打印卷/xx_卷面.docx"  --expect "打印卷/xx_expect.json" --kind paper
   python scripts/audit_paper_docx.py --docx "打印卷/xx_答案册.docx" --expect "打印卷/xx_expect.json" --kind answers
   ```
   八项：可解析 / 题干逐字 / 零泄漏（或答案覆盖）/ 表格数 / 代码块 / A4+页码 / 字号白名单 / 无 md 残渣。
   **任一项 FAIL 就改 spec 重排，不要手动去改 docx**——手改的下一版一定被覆盖。

4. **量版式（脚本查不出的那部分）**：导出 PDF 逐页看，按「正文块最大 y ÷ 版心高」算填充率，
   **<10% 就是孤页**（初版答案册曾有两页只有 1 行：4.9%、2.1%，肉眼翻页容易漏）。
   判据与手法见 `references/layout-rules.md`。

5. **交付**：清文档属性（生成器已做）→ 过凭据闸门 → 提交。
   **`.gitignore` 里通常有 `*.docx`**，产物会静默不入库——在 `.gitignore` 末尾加白名单
   `!打印卷/*.docx`，比每次 `git add -f` 可靠。

## 版式判据（踩过的，直接照做）

| 现象 | 判据 / 做法 |
|---|---|
| 孤页（一页只有一两行） | 填充率 = 正文块最大 y ÷ 版心高；**<10% 判孤页**，回头改分页策略 |
| 卷面页数虚高 | **只给「应用题/设计题」`page_break_before`**；每个大题都分页会留半页空白（曾 8 页 → 6 页） |
| 选项被拆成四行 | 按**估算宽度**判，不按字数：CJK 12pt≈12pt、ASCII≈6.2pt，与版心 470pt 比。按字数会把 `A. n·log₂n` 也拆开 |
| 代码块被页脚切断 | 代码块每行 `keep_with_next=True` 串起来，整块不可分 |
| 题干在页底、书写空间在次页 | 答题区用空段落 + `keep_with_next` 链，让「题干+空间」整体挪页 |
| 填空下划线撑破行 | 下划线长度有上限：源 md 6 个半角，加到 12 会把题干顶到第二行、留个光秃秃的 `______。` 单独成行 |
| 表格列数对不上 | 单元格里的 `\|x\|` 会被当竖线撑破表格；写 `\lvert x\rvert` |

## 环境坑（Windows + 沙箱，实测）

- **`New-Object -ComObject Word.Application` 在沙箱里会被直接杀掉**（pwsh exit=1，只打出第一行），
  表现是「Word COM 反复 RPC 失败 / 弹修复对话框」。**WPS 的 COM 能用**：
  `New-Object -ComObject Kwps.Application`，且 `$app.Name` 会报 Microsoft Word（WPS 注册成 Word 兼容 COM）。
  导出 PDF：`$doc.SaveAs2($out, 17)` → `$doc.Close(0)` → `$app.Quit()`。
- 只能 `GetActiveObject` 接管已有实例；接管不到时先把残留的隐形 WINWORD 关掉，否则拿不到写权限。
- **PowerShell 里 `~$` 开头的路径必须用单引号**：双引号会当成变量 `$机组成原理…` 展开成空串，命令静默失败。
  同理 `"..._第$_套.docx"` 里 `$_套` 被当成变量名 → 必须写 `${_}套`。
- **Word 的锁文件 `~$xxx.docx` 会混进暂存区**：`.gitignore` 挡不住，因为 `!打印卷/*.docx` 白名单把它们也放行了。
  提交前 `git status` 看一眼，`git rm --cached` 掉。
- 页数从 PDF 头部数 `/Count` 与 `/Type /Page`；**图有没有真渲染**数 `/Subtype /Image` 的 Width/Height
  （8×4 的掩码位图 = 没有正文图）。
- WPS 与 Word 行距有差，同一份文件页数可能差 1 页（实测第 2 套 Word 记 4、WPS 出 5）——报页数时注明用哪个排的。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/build_paper_docx.py` | spec → 卷面 + 答案册 + `_expect.json`。`--selftest` 造 2 大题 3 题跑通全链 |
| `scripts/audit_paper_docx.py` | 八项对账。`--selftest` 造 8 个夹具，逐项验证能真报错 |

两个脚本都只用标准库读 docx（zipfile + ElementTree），审计那侧不依赖 python-docx；
生成侧需要 python-docx（`<python 环境目录>` 里有）。

```bash
python scripts/build_paper_docx.py --selftest
python scripts/audit_paper_docx.py --selftest
```

## 交付前检查

1. 卷面 `audit` 八项全 PASS（重点第 3 项零泄漏、第 6 项 A4+页码）
2. 答案册 `audit` 八项全 PASS（重点第 3 项答案覆盖）
3. PDF 逐页看过，**无填充率 <10% 的孤页**
4. 代码块没被页脚切断、选项没被拆成四行、表格没撑破
5. 卷面里搜 `**`、`##` 为 0（审计第 8 项已覆盖，人工再确认一遍打印预览）
6. `.gitignore` 已加 `!<目录>/*.docx` 白名单；`~$` 锁文件没进暂存区
7. 提交前过凭据闸门

## 边界

- **只排"已经选好题"的卷子**。选题、分级（A/B/C/D 卷）、考点覆盖是 `exam-review-kit` 的活。
- **不改题面文字**。题干从 md 逐字搬；要改题面回源 md 改，改完重新生成——手改 docx 会在下一版被覆盖。
- 不负责"从零编题"。spec 里的题目得先有来源（真题、题库、讲义例题）。
- 页数无法在无 Word/LibreOffice 的机器上精确预判；本机 WPS COM 是唯一能导出 PDF 的路，
  拿不到就只报"未复测"，不要凭想象写页数。
