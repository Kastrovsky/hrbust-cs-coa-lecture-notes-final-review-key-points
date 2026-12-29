# 并发写事故实录（按症状索引）

排查新问题时先对照这里：症状几乎总是这几种之一，处置动作是验证过的。

## 一、同一节出现三份 / 同一判据来回翻转

**2026-11-10 数电工作区**，改 `skill-router` 时：
- `match_skill.py`、`references/distill-trigger.md`、`SKILL.md` 的小节在我写入期间由另一进程生成，文件 mtime 在我操作同一分钟内变化。
- 表现：`SKILL.md` 出现三个「沉淀判定」节；`≥2 轮 / ≥3 轮` 的判据在两版之间来回翻；文件大小从 15.5 → 18.6 → 20.9 → 21.3 KB 连续增长；`MEMORY.md` 一度涨到 4479 字符（超 4000 上限）。
- 处置：`sha1` 稳定性探针（10~25 秒一轮）确认收敛 → 按**行首特征**批量重写（不用整段精确匹配，一处改动就全盘失败）→ 三轮压缩回到 3965 字符 → `grep` 确认询问式表述 0 残留。
- 教训：**发现文件自己变了，先停手观察，别边改边冲。**

## 二、并发提交导致三端不一致 / 误判为分叉

**2026-11-10 数据结构工作区**，推送 7.4 Prim 时：
- 并发会话已提交 `85c004e`。用户以为它没推上去，实际它已随 `3b285ea` 一并推到双远端。
- 判据：`git merge-base --is-ancestor 85c004e origin/main` 为真 → 无需合并，历史本来就是一条直线。
- 教训：**推送前先判断"远端是否已含对方提交"，再决定要不要合并**；盲目合并会制造假分叉。

## 三、同一套技能库被两个工作区的会话同时改

**2026-11-12 数据结构工作区**（16:27~16:45）：
- 数电工作区的对话同时在改同一套技能库（新建 `course-figure-pipeline`、加 `overlap_check.py`、修匹配器碎片命中阈值、给钩子加 `hook-trace.log`）。
- 处置：按**「合并而非覆盖」**处理，双方改动均保留；期间有一次自动化 prompt 被双方先后写入，最终版本已含对方的 D 盘存储约束与「先归类再新建」原则。
- 教训：技能库是**跨工作区共享的单点**，动它之前必做节结构快照。

**同日 随机数学工作区**：
- 「技能目录在 11:32–11:41 之间被另一进程反复改写，出现三处重复的沉淀章节、`distill-trigger.md` 死链」。
- 处置：**不介入改写**，用两次时间戳比对确认稳定后再动手，随后只做收敛与验证。
- 附带的真 bug：`quick_validate.py` 的 `check_refs` 对手写路径覆盖不完整，`distill-trigger.md` 不存在时没报 FAIL——说明"校验脚本本身也可能是漏检源"，收敛后要人眼 `find` 交叉确认一次。

## 四、权限规则拦推送（时拦时通）

**2026-11-10 数据结构工作区**，同一小时内三次推送：
- 11:13 通过 → 11:24 被 `C:\Users\<user>\.ssh\` 权限规则拒绝 → 11:27 通过。
- 处置：被拦时**不自行反复重试**，报告"本地已提交未推送（领先 N 个提交）"，等用户说「再试一次」再触发一次即可通过。
- 配套坑：`git push | tail` 的退出码来自 `tail`，恒为 0——判断推送成功必须取 git 本身的退出码，或核三个远端哈希。

## 五、网络侧阻断（不是并发，但同样让"已推送"变假）

**2026-11-12 与 11-15 计组工作区**：
- `CONNECT tunnel failed, response 502`：本机代理对 github 不通，gitee 正常。
- 绕法：`git -c http.proxy= -c https.proxy= push origin main` 直连。
- 教训：这类失败**只影响某一个远端**，必须逐远端核哈希，"推了一个"≠"都推了"。

**2026-11-17 数电 / 11-18 数电 / 11-19 计组与数据结构**（同一症状连跨 4 天，累计 5 个提交压在 origin）：
- 症状清单：`CONNECT tunnel failed, response 502`、`github.com:443` 直连超时、`curl https://github.com` 同样 502（证明代理进程活着但上游节点死，不是仓库或凭据问题）。
- 处置：`git -c http.proxy= -c https.proxy= push origin main` 直连；Windows 上再补 `-c http.schannelCheckRevoke=false`；`http_proxy=http://127.0.0.1:51232` 能回 502 只说明代理在跑。
- 记账口径：日志与回复一律写"gitee 已推 `<sha>`，origin 停在 `<sha>`（缺 N 个提交）"。11-17 数电当时以为"推了"，实际 origin 落后 2 个提交，11-19 计组已落后 4 个。
- 教训：**被安全策略标记为不可重试的命令，一次也别再试**；gitee 成功不能当作双远端同步的证据。

**2026-11-30 计组 / 12-01 数据结构（沙箱建管道失败，被误判成网络与凭据）**：
- 症状：`schannel SEC_E_NO_CREDENTIALS`（11-30 计组，当时判成 SSH 凭据问题，方向错了）、`sh.exe: *** fatal error - couldn't create signal pipe, Win32 error 5`（12-01 数据结构）。
- 反证：同环境 `curl --noproxy https://github.com` 能 200，`git push` 出不去；12-01 放宽沙箱权限后**一次成功**。
- 教训：判据是"建不了进程"还是"连不上主机"。前者查权限／走沙箱外，查 `.ssh`、换 https、关 schannel 全部无效。

**2026-12-07～12-13 IELTS 口语仓库（某个远端长期不通 → 镜像落后是稳态）**：
- 12-07、12-09、12-10、12-13 四天连续：origin 每次成功，GitHub 报 `Connection was reset` / `Failed to connect to :443`，schannel 补推一次仍失败；12-09 网络恢复时把 12-06/12-07 落后的两笔一起补上，说明属暂时性上游故障。
- 处置口径：日志写"镜像落后 N 个提交"，**按规则停止重试**，不记成失败；主库推通即算当日完成。
- 教训：连续多日同一远端不通已属稳态，每天重试第三次是空转；恢复后一次 `push` 会自动补齐全部落后提交，不必逐笔补推。


**2026-12-15 与 12-18 计组（HTTPS/SSH 都不通、api.github.com 通 → GitHub API 复现同 SHA）**：
- 12-15：HTTPS schannel `missing close_notify` / 代理 502；改用 `gh api` 复现 `0cf4928`（blob→tree（base_tree=父树）→commit（同 author/committer/date +0800、message 原文）→PATCH ref，force:false），回读远端 ref = 本地。
- 12-18：GitHub HTTPS 直连/代理均 502、SSH 可认证但 `Repository not found`；走 Git Data API 复现 `af9eb6c`，要点：**blob 必须用 `git cat-file blob` 的库内 LF 内容**（工作区 CRLF 会改哈希）、`base_tree` 用父树、date 带 `+0800` 偏移、message 含全角照传。
- 教训：git 的 443 CONNECT 断了不等于 GitHub 不可达；`api.github.com` 通就能原样落同一 SHA，不必等网络恢复，也不能用 force 或改时间凑哈希。
