# 超星学习通作业页：结构与抓取要点

记录的是在 `mooc2-ans.chaoxing.com` + `mooc1.chaoxing.com` 上实际跑通过的一条链路。
平台改版会让选择器失效，但**层级关系**（课程页 → iframe → 作业列表 → 作业详情）基本不变。

---

## 〇、执行方式（两条硬规矩，2026-11-19 再次踩到）

**规矩 1：登录到抓完，必须在同一条 Bash 命令里跑完。**

`playwright-cli` 的 daemon 在**每次 Bash 调用结束时被回收**，下一次调用会打印
`Browser 'default' is not open`。`--persistent --profile=…` **救不回来**——浏览器是被强杀的，
cookie 来不及落盘，下一次 `open` 还是未登录状态。
所以把「open 登录页 → fill 账号 → fill 密码 → click 登录 → goto 课程页 → goto 作业页 → 取数据」
写成一个 `.sh` 一次执行，中途不做跨调用的状态依赖。

**规矩 2：`run-code` 的返回值必须用 base64 传出。**

CLI 的 stdout 会把中文按 latin1 打出来（`下图` → `ä¸‹å›¾`），返回 JSON 字符串还会叠加
`\u` 与 `\"` 的转义连锁，Python 侧 `json.loads` 直接抛 `Invalid \escape`。正确写法：

```js
return 'B64:' + Buffer.from(JSON.stringify(data), 'utf8').toString('base64');
```

```bash
playwright-cli run-code "…" 2>&1 | grep -o 'B64:[A-Za-z0-9+/=]*' | cut -c5- > out.b64
python -c "import base64,json,sys; d=json.loads(base64.b64decode(open('out.b64').read().strip()).decode('utf-8')); …"
```

纯 ASCII 过管道，零转义、零乱码。

---

## 一、页面层级

```
mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu?courseid=…&clazzid=…&cpi=…&enc=…&t=…
  └─ 课程主页（外壳，只有导航和 iframe 占位）
       └─ <iframe src="https://mooc1.chaoxing.com/mooc-ans/…">
            ├─ /work/list          作业列表
            └─ /work/doHomeWorkNew?courseId=&classId=&workId=&enc=…   作业详情
```

**关键事实**：`mooc1.chaoxing.com` 与 `mooc2-ans.chaoxing.com` 是**两套独立鉴权**。
浏览器在 `mooc2-ans` 里登录，并不等于在 `mooc1` 里有会话——但**外壳页面里的 iframe 会带着已建立的会话正常加载**。

**什么时候可以 goto `mooc1` 的 URL（2026-11-19 修正）**：
- ❌ 新开浏览器、还没登录就 `goto` 课程页或 iframe 地址 → 一定跳登录页；
- ✅ **同一会话内**先 `goto` 课程外壳页（`page.title()` 变成课程名，证明 iframe 已加载），
  之后 `goto` `mooc1.chaoxing.com/mooc-ans/mooc2/work/task?…` **是可以的**，实测能直接取到 `.questionLi`。
  这条路比"在 iframe 里逐份点"更省事，且每份作业仍然单独一次 `goto`、单独落盘。

判断是否已建立 `mooc1` 会话的土办法：`page.frames()` 里出现 `/work/list` 的 URL 即视为就绪。

---

## 二、登录

- 登录页：`passport2.chaoxing.com/login`（或从课程页被重定向过去）。
- 账号是**手机号**；密码框是 `input[type=password]`。
- **密码含 `@`、`/` 等特殊字符时**：`fill()` 走的是 CDP 直接设值，不会被 shell 转义，但要先 `eval` 确认 `input.value.length` 等于真实长度，排除"看似填了其实为空"。
- 失败提示「账号密码错误，错误输入5次后将被冻结15分钟」——**连续失败 2 次就停手**，不要试第三次，直接向用户要正确密码。

## 三、抓作业列表

在课程页里：

```python
fr = page.frames.find(lambda f: "work/list" in f.url)
items = fr.eval_on_selector_all(
    "li[data]",
    "els => els.map(e => ({name: e.innerText.trim(), url: e.getAttribute('data')}))")
```

- `li[data]` 的 `data` 属性就是该作业详情页的**相对或绝对 URL**，直接 `goto` 即可（同一 iframe 内跳转，不掉登录态）。
- `innerText` 里通常带 `状态：未交 / 已完成 / 待批阅` 与截止时间，**把它一起记下来**——写文件头表格要用。

## 四、抓作业详情（题目）

```python
qs = fr.eval_on_selector_all(
    ".questionLi",
    """els => els.map(e => ({
        t: e.getAttribute('typename'),
        x: e.innerText
    }))""")
```

- `.questionLi`：每题一个容器；`typename` 属性给题型（`单选题`/`多选题`/`简答题`）。
- `innerText` 会把题干、选项、答案区、得分全部按行拍平，**这正是 `parse_dump.py` 的输入格式**。
- 图片公式/结构图在 `innerText` 里表现为**空行**——选项区出现 `A` 后面紧跟空行，就说明该项是图片。

### 扁平化文本的规律（`parse_dump.py` 依赖它）

```
1. (单选题, 1分)            ← 首行：序号 + 题型 + 分值（简答题没有分值）
                             ← 空行
I/O 设备通常可以分为三类    ← 题干，可能多行、可能含图（图 => 空行）
A                            ← 选项字母单独一行，可能是 "A" 或 "A."
                             ← 空行
人机交互设备…                ← 选项正文；若这里直接是下一个字母，则该选项是图片
我的答案:D                   ← 仅已完成作业有
:缓存-主存;                  ← 答案内容，冒号开头
正确答案:D                   ← 仅已完成/已公布答案的作业有
:缓存-主存;
1分                          ← 得分，0 分说明判错
AI讲解                       ← 噪声，丢弃
```

**两个必须警惕的异常**

1. **答案行串行**：出现 `正确答案：C、D你` 这种（全角冒号 + 字母后跟汉字）。这是页面里别的内容混进了同一容器。
   `parse_dump.py` 会判为 `answer_source="suspect"` 并打印告警——**这种答案不能直接采信**，要按教材判定或在正文明确标注争议。
2. **选项字母重复**：同一题里出现两套 `A~D`（一套正文为空、一套有正文），说明结构串行。同样会告警。

---

## 五、稳定性：一次一份

批量循环抓多份作业会报：

```
Target page, context or browser has been closed
```

**对策**：一份作业一次脚本调用，逐份落盘 `a1.json` … `aN.json`，最后再统一解析。
`playwright-cli` 的 daemon 在每次 Bash 调用后都会重置，因此 **`open` 与后续操作必须写在同一条命令里**；跨调用保持登录要用 `--persistent --profile=<dir>`。

## 六、截图与读图

- 有的题（公式选项、结构图）只能靠截图认读：`locator(".questionLi").nth(i).screenshot(path=...)`。
- **`ViewImage` 偶发 `[SENSITIVE_CONTENT_UNAVAILABLE]` 或返回空白，不等于图坏了**——等一会儿重试通常就正常。重试仍失败再考虑换裁图区域或放大。
- 读图时一次只看一题，问法要具体（"把题干和四个选项逐字转录，公式用纯文本描述"），比"这题选什么"可靠得多。
- 公式题**必须放大后逐位核对**数字（`0.111000` 与 `0.101100` 差一位，整题作废）。
- 题图本身在 `img[src]` 上是 CDN 直链（`p.ananas.chaoxing.com/star3/origin/…png`），但**脱离会话直接 curl 会 403**，
  所以在页面里截图，不要下原图。
- **"这图是哪张教材图"的判法：拿课件原图逐格比对**，比凭印象判断可靠得多。
  本仓 `图/课件/P4xx.png` 就是逐页导出的课件页，`grep` 讲义 md 里的 `![P468 …]` 能直接定位到对应页。
  例：第8章"这三种多发技术图怎么分"——`P468` 同刻度纵向堆叠（超标量）、`P469` 细分拍阶梯密集（超流水）、
  `P470` 三条各占四格错开一拍 + 右侧单独一条标 IF/ID/EX/WR（超长指令字）。**右侧有那条图例、左边只三条 → VLIW**。

## 七、课程归属回验（最贵的一次返工，务必先做）

登录后桌面是「我学的课」列表，一个账号下有几十门课，`.playwright-cli/page-*.yml` 里每个
`listitem` 的 `/url` 带 `courseid=`，紧跟的 `heading > link` 文本才是课程名。
**不要凭课程名点课**：实际踩过的一次是——

| | courseid | clazzid | 课程名 | 教师 |
|---|---|---|---|---|
| 用户链接 | `266652771` | `153519265` | 数据库系统 | 陈瑞 |
| 实际抓的 | `244490449` | `155635765` | 计算机组成原理-计算机学院 | 曲中水、朱素霞等 |

两者都在同一个课程列表里、都是本学期在修的课，页面不会报任何错，
6 份作业题号连续、答案合法、`check_md.py` 全 PASS——**只有课程 ID 不对**，整批作废。

正确顺序：

1. 从用户链接抄下 `courseid`/`clazzid`。
2. 在课程列表快照里**按 ID 搜**，找到对应 `listitem`，确认课程名与用户描述相符，再点进去。
3. 进课程页后读 iframe 的 `src` 或任一作业详情页 URL，取其中的 `courseId`（大写 I）。
4. `python scripts/verify_course.py --url "<用户链接>" --claim-url "<作业页 URL>"` → 必须 PASS。
5. 之后才开始抓 `.questionLi`；每抓一份追加一次 `--claim-url`。

课程列表快照形如：

```yaml
- listitem:
  - link:
    - /url: https://mooc1-2.chaoxing.com/visit/stucoursemiddle?courseid=266652771&clazzid=153519265&...
  - generic:
    - heading:
      - link "数据库系统" [ref=f2e48]
```

注意 `stucoursemiddle?courseid=` 里的 ID 才是课程 ID；`cpi` 是用户/机构参数，不是课程 ID，
不要拿它比对。同一门课换个班 `clazzid` 会变，`courseid` 不变。

## 八、落盘的 JSON 会被双重编码

```python
data = json.loads(open(path).read())
if isinstance(data, str):
    data = json.loads(data)      # 第二次
```

`parse_dump.py` 的 `load_dump()` 已经处理这一步，别在外面又 `json.loads` 一遍。
