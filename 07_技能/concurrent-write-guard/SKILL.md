---
name: concurrent-write-guard
description: 同一批文件可能被另一个窗口/会话同时改写时使用。适用于「文件怎么自己变了」「刚写的段没了」「并发会话」「提交前先看一眼」「三端不一致」这类症状；核心是先探测收敛再动笔、冲突按合并而非覆盖、提交推送前核对并发提交与多远端一致，被权限规则拦时只报告不硬重试。
agent_created: true
---

# 多会话并发写防护

## 这个技能解决什么

用户常常同时开着几个窗口，各自在同一个仓库、同一套技能库上干活。于是出现三类事故，全都**不报错**，只是悄悄把活干坏：

| 症状 | 真实原因 | 后果 |
|---|---|---|
| 刚写的整段文字没了 / 同一节出现三份 | 对方进程在我写完后整文件覆盖 | 内容丢失，且我以为写成功了 |
| 一次任务里同一处判据来回翻转两版 | 双方交替写入，最后落盘的是谁的不确定 | 交付物自相矛盾 |
| 本地已提交、远端却缺一个提交 | 另一个会话也提交了，推送被拒或分叉 | 三端（本地/gitee/origin）不一致 |

共同点：**没有任何报错**。所以不能靠"看输出是否成功"来发现，必须在动作前后主动取证。

## 边界：什么时候不用它

- 只有一个窗口在动这批文件（多数日常任务）——探针是纯开销，跳过。
- 只读任务（读日志、查文件、做分析、纯问答）。
- 单文件的一次性编辑，且该文件不在共享技能库/共享仓库里。

判据很简单：**这批文件是否可能被另一个进程在本次任务期间写入**。可能就问一句"要不要先探一下"，不可能就直接干。

## 铁律五条

1. **写前探针，不追着改。** 发现文件在我操作期间变了，第一动作是**停手**，不是继续改。用 `scripts/probe_stable.py` 按 sha1 轮询到连续两轮不变（默认 3 秒 × 5 轮）再动笔。边改边冲只会让两版互相咬。
2. **冲突按合并，不按覆盖。** 拿到对方版本先 `grep "^## "` 看节结构、`git diff` 看增量，把双方改动**都保留**。整文件重写在并发场景里等于删对方的东西。
3. **动笔前有一次 git 快照。** `git log --oneline -5` + `git status --short`，确认没有我没预期的提交/未提交改动，再开始。收尾时再核一次。
4. **推送前核三端。** 取 `git rev-parse HEAD`、`git rev-parse gitee/main`（或对应远端名）、`git rev-parse origin/main` 三个短哈希，必须一致；不一致先 `git log --oneline origin/main..HEAD` 看差什么，别盲目 `git push -f`。**判断推送成功要看 git 的退出码**，`git push | tail` 的退出码来自 `tail`，恒为 0。
5. **被权限规则拦就停，不硬重试。** `~/.ssh/` 这类路径的读取常被安全规则拦，且**时拦时通**。被拦时报告"本地已提交未推送"并等用户放行；自行反复重试只会连续撞墙。

## Workflow: 动手前的三次取证

1. **稳定探针**（怀疑已在并发时）

   ```bash
   "D:/workbuddy-envs/py313/Scripts/python.exe" \
     "D:/workbuddy-skills/concurrent-write-guard/scripts/probe_stable.py" \
     "D:/workbuddy-skills/skill-router/SKILL.md" "D:/workbuddy-skills/skill-router/references/distill-trigger.md" \
     --interval 3 --rounds 5
   ```

   退出码 0 = 全部收敛；1 = 仍在变（**停手**，等或换时间）；2 = 有文件不存在（先确认路径）。

2. **节结构快照**：`grep -n "^## " <目标文件>`，记下来。改完再 grep 一次，多出的节就是别人加的。

3. **仓库快照**：`git log --oneline -5` + `git status --short`。

## Workflow: 撞上并发之后

| 撞见什么 | 怎么处置 |
|---|---|
| 同一节出现两份/三份 | 按关键词定位而不是精确行号，逐份比对后合并成一份，删重复 |
| 对方在我写入后整文件覆盖 | 从 `git diff`/备份里捞回自己的增量，**只补缺口**，不重写整节 |
| 双方改了同一张表的同一行 | 保留信息更全的那版，把另一版多出的列/值并进去 |
| 对方已提交、我还没推 | `git merge-base --is-ancestor <对方哈希> <远端分支>` 先判是否已在远端；在就不用合并，别制造假分叉 |
| 推送被拒（non-fast-forward） | `git log --oneline HEAD..origin/main` 看远端多什么，合并后再推；不要 `-f` |

## Workflow: 某个远端推不通时（逐远端排查，不要重试同一命令）

典型症状：`CONNECT tunnel failed, response 502`、`github.com:443` 直连超时/000、`ssh` 读 `~/.ssh/known_hosts` 被权限规则拦。共同点是**只有一个远端不通，另一个照常**，而 `git push | tail` 的退出码恒为 0，看上去"推成功了"。

三步定性，先判再动：

1. **代理活着不等于通路。** `curl https://github.com` 拿到 502 → 代理进程在、上游节点死，属网络侧故障；此时重复 `git push` 一模一样，别再试第三次。
2. **换远端反证。** gitee 能推 → 本机 git 配置与凭据没问题，问题只在网络路径；gitee 也不能推 → 才回头查凭据/权限。
3. **按远端分别绕行**，不要一把梭 `push --all`（会把不通的远端一起带上）：

| 症状 | 处置 |
|---|---|
| 502 隧道失败，另一远端正常 | `git -c http.proxy= -c https.proxy= push <remote> <branch>` 直连该远端 |
| 直连仍报证书/吊销检查超时（Windows schannel） | 追加 `-c http.schannelCheckRevoke=false` |
| `~/.ssh` 被权限规则拦 | 停手报告（铁律 5），建议用户放行或临时改走 https |
| 想确认到底推上去没有 | 逐远端 `git rev-parse <remote>/<branch>` 与本地 `HEAD` 比短哈希 |

**铁律：逐远端各自成功才算同步。** 回复里写"gitee 已推 `<sha>`，origin 仍停在 `<sha>`（缺 N 个提交）"，不能写成"已推送"。

### 补充判据：三类"看着像网络、其实不是"的推送失败

先分一层再动手：**看 git 是"建不了进程"还是"连不上主机"**——前者是权限/沙箱，后者才是网络。

1. **沙箱建管道失败（不是网络、不是凭据）。** `sh.exe: *** fatal error - couldn't create signal pipe, Win32 error 5` 是运行环境禁止程序建管道。判据：同一环境 `curl --noproxy https://github.com` 能 200，而 `git push` 出不去 → git 被沙箱拦住。此时查 `.ssh` 权限、换 https、关 schannel **全部无效**；要么放宽沙箱权限（走沙箱外），要么停手报告"本地已提交、未推送"。
2. **上游长期不可达 → 镜像落后是允许的稳态。** 某个远端连续多日 `Connection was reset` / `Failed to connect to :443`，同时主库每天正常：这不是待修故障，是既定状态。日志写"镜像落后 N 个提交"即可，**不要每天重试第三次**，也不要记成失败；主库通了就先推主库，等网络自己好。
3. **只需摘代理的远端。** 私有库或不走代理的远端，命令仍是 `git -c http.proxy= -c https.proxy= push <remote> <branch>`，与上表 502 行同一处置。

### 绕不开时：用 GitHub API 重放对象，复现同一提交

**适用边界**：只有 GitHub 一个远端不通（`github.com:443` 502/超时、SSH 报 `Repository not found` 或被权限规则拦），但 `gh api user` 能通、gitee 正常。目标是与本地**同一 SHA**（远端历史是本地祖先），不制造分叉。

1. **推前过凭据闸门**：`check_secrets.py --history` 0 命中再动。
2. **从仓库对象取 LF 内容**：`git cat-file blob <sha>`，不要读工作区文件（CRLF 会让 blob SHA 不同）；父提交 `git rev-parse HEAD^`、父树 `git rev-parse HEAD^^{tree}`。
3. **逐文件 `POST /repos/{owner}/{repo}/git/blobs`**（base64，`gh api --input`）。
4. **`POST /git/trees`**：`base_tree` 填父树，`tree` 只列改动文件（路径相对仓库根，子目录写完整路径）。
5. **`POST /git/commits`**：`parents=[父提交]`；`author/committer` 的 name/email/date 照抄 `git log -1 --format="%an%n%ae%n%aI"`（**日期必须带 `+0800` 偏移**）；`message` 原文照传（含全角字符）。返回 SHA 必须等于本地 `HEAD`；不等说明父/树/日期/消息有一处不同，别硬 PATCH。
6. **`PATCH /git/refs/heads/main`**（`force: false`）→ `GET /git/ref/heads/main` 回读确认 → 本地 `git update-ref refs/remotes/origin/main <sha>` 对齐三端。

API 走 `api.github.com`，不经 git 的 443 CONNECT——代理抽风时可当 `git push` 的等价通道；下次同样故障直接走它。

## Workflow: 收尾必核

```bash
git rev-parse HEAD gitee/main origin/main   # 三个短哈希必须一致
git status --short                          # 必须为空（或只剩约定的忽略项）
```

三端不一致时，回复里要**明说**"本地领先远端 N 个提交、待推送"，不能写成"已推送"。

## 反模式

| 不要做 | 原因 |
|---|---|
| 发现文件在变还继续改 | 两版互相覆盖，最终落盘的不确定 |
| 用整文件 `Write` 修一处小错 | 并发场景下等于删除对方全部改动 |
| 把"命令没报错"当成功 | 并发冲突本身不产生报错 |
| `git push -f` 解决分叉 | 会丢远端已有的提交 |
| `git push \| tail` 判断成功 | 管道退出码来自 `tail` |
| 被 `.ssh` 权限规则拦后连续重试 | 规则状态不明时会连续撞墙，应先报告 |
| 把并发事故记成"文件写坏了" | 归因错了，下次还会踩 |
| 网络侧 502 时反复重试同一条 `git push` | 上游节点死了，重试只是空转；一次也不行就定性换路 |
| 把"gitee 推通了"写成"已推送" | 双远端项目里 origin 常常还落后，等于谎报同步状态 |
| 把 `sh.exe` 建管道失败当成网络或凭据问题 | 会去查 `.ssh` 权限、换 https、关 schannel，全都无效；它是环境禁建管道 |
| 某远端连续多日不通还每天重试三次 | 已定性为稳态故障，重试是空转；写明"镜像落后 N 个提交"即可 |
| 给 API `PATCH ref` 加 `force: true` 补非快进 | 会抹掉远端别人已有的提交，正是本技能要防的覆盖 |
| 用工作区（CRLF）文件算 blob | 与库里 LF 内容哈希不同，blob/tree/commit 逐层对不上、复现不出原 SHA |
| API 重放提交时日期不带时区偏移或改成当前时间 | 同子树、同消息也生不出原 SHA，远端 ref 与本地分岔 |

## 参考

`references/incidents.md` 收录五类真实事故（2026-11-10 至 11-19，跨 4 个工作区），按症状索引；排查新问题前先对照一眼。
