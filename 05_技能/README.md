# 07_技能 · 配套技能包（Skill Pack）

> 这些技能是本仓库在整理「讲义 / 考点 / 真题 / 试卷」过程中沉淀下来的可复用工作流（纯 Markdown 说明 + 少量脚本）。
> 每个子目录一份 `SKILL.md`（有些带 `scripts/`、`references/`）。可直接复制到你自己的 skills 目录使用，也可只当方法论文档读。
> 全部已做**脱敏**：不含任何个人路径/姓名/邮箱/凭据。

## 一览

| 技能 | 一句话 | 什么时候用 |
|---|---|---|
| [`handwritten-study-notes`](handwritten-study-notes/SKILL.md) | 五段式讲义写作（是什么→公式→例题→拓展→考法） | 把教材/课件/板书整理成能背能考的章节笔记 |
| [`exam-review-kit`](exam-review-kit/SKILL.md) | 照片/扫描件/课件 → 考点速查 | 真题提炼考点、速查表、资料巡检对账 |
| [`exam-focus-extract`](exam-focus-extract/SKILL.md) | 老师划重点 → 单独一份可复习 Markdown | 「这几题必考」「期末重点」 |
| [`exam-paper-docx`](exam-paper-docx/SKILL.md) | 试卷排版成 A4 可打印 docx ＋ 答案册 | 出练习卷 / 模拟卷 Word |
| [`question-bank-crossref`](question-bank-crossref/SKILL.md) | 知识点 ↔ 题号互查、校验引用存在 | 「这个考点在真题第几题」 |
| [`md-render-audit`](md-render-audit/SKILL.md) | Markdown 渲染审计（公式/表格/围栏/锚点） | 交付前自检、显示不出来时排查 |
| [`deliverable-reconcile`](deliverable-reconcile/SKILL.md) | 文档事实对账（链接/输出/图片是否存在） | 「答案要能自证」、收尾校验 |
| [`prepush-secret-gate`](prepush-secret-gate/SKILL.md) | 提交前凭据闸门（账号/口令/手机号/令牌） | 开源/推送前把敏感信息挡在仓库外 |
| [`math-formula-audit`](math-formula-audit/SKILL.md) | 公式完整性审计与补全 | 公式缺失/`$$` 配对检查 |
| [`course-figure-pipeline`](course-figure-pipeline/SKILL.md) | 课件 PDF/照片 → 插图（裁图、限宽、改写引用） | 讲义配图、换清晰原图 |
| [`tmp-hygiene`](tmp-hygiene/SKILL.md) | 临时产物清理（分类 dry-run → --apply） | 任务收尾清理 |
| [`concurrent-write-guard`](concurrent-write-guard/SKILL.md) | 并发写入防冲突（先探测收敛再写） | 多窗口同时改同一批文件 |
| [`chaoxing-homework-archive`](chaoxing-homework-archive/SKILL.md) | 超星作业归档（原图题干＋折叠答案＋章节链接） | 网课作业导出整理 |
| [`course-study-kit`](course-study-kit/SKILL.md) | 教材 → 章节→知识点结构化课程资料 | 一门课从零整理成体系 |

## 怎么用

1. 直接把对应目录拷到你的 agent skills 目录（或任意位置，读 `SKILL.md` 照着做）；
2. 带 `scripts/` 的技能：先看 `SKILL.md` 里的用法，再用 `python scripts/xxx.py --help`；
3. 三个最常用的收尾闸门：
   - `md-render-audit/scripts/render_audit.py <file>` —— 渲染审计；
   - `deliverable-reconcile/scripts/reconcile.py links <dir> --ext md` —— 相对链接对账；
   - `prepush-secret-gate/scripts/check_secrets.py --staged` —— 凭据闸门。

## 版权

技能说明与脚本随本仓库同许可证发布（CC BY-NC-SA 4.0，禁止商用）。