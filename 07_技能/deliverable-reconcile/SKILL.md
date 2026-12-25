---
name: deliverable-reconcile
description: 文档里声称的事实要与真实产物对账时使用。适用于「把程序输出贴进文档」「答案要能自证」「这段输出是不是真的」「图片链接断了」「文档和代码对不上」这类收尾校验；核心是三条机器闸门——配套程序只增不删且零警告、文档输出块逐行比对程序真实 stdout、文档里每个相对链接与图片实际存在。适用面覆盖讲义、作业归档、真题解析等一切带可运行验证物或外部资产的文档。
agent_created: true
---

# 交付物对账

## 这个技能解决什么

文档写完、看着挺对，实际有三类隐性错误，人眼扫一遍基本发现不了：

| 隐性错误 | 为什么会发生 | 机器闸门 |
|---|---|---|
| 文档里的"程序输出"其实是手抄/概括的 | 边跑边抄，或先写输出再补程序 | `reconcile.py outputs` 逐行比对真实 stdout |
| 改程序时顺手改了既有演示，旧结论悄悄变了 | 直接改函数体 | 只增不删 + 编译零警告 + 旧输出不变 |
| 图片/附件链接断了 | 压缩把 `.png` 转成 `.jpg`，文档还写 `.png` | `reconcile.py links` 查每个相对路径 |

三条都是**确定性检查**，几秒钟跑完，比人眼可靠得多。这个技能的主角就是这三道闸门。

## 边界：什么时候不用它

- 纯文字文档（没有配套程序、没有图片/附件引用）：只剩 `links` 可用，`outputs` 不适用。
- 真题解析、模拟卷这类"答案来自教材/官方"的文档：**答案不由程序产生**，程序只做辅助验算，闸门降为"验算结果与文档结论一致"。
- 一次性查询、临时脚本试跑：不需要成稿，不跑闸门。

## 六条铁律

1. **答案要能自证。** 算法题、计算题的结论必须由一个能跑的程序产出，不是手算完再写文档。手算只用来**交叉验证**程序。
2. **程序文件只增不删。** 新增功能写成新函数，在 `main` 末尾追加一次调用；**已存在的函数体和既有演示调用不动**。必须改时先备份原文件，改完对比旧输出。
3. **编译零警告。** C 用 `gcc -Wall -Wextra -std=c11`，Python 用 `python -W error` 视情况。有警告先修，不带着警告交付。
4. **输出不许手抄。** 文档里的输出块必须由程序真实 stdout 粘贴而来，且前面加 `<!-- verify: 命令 -->` 标记，交付前跑一次比对。
5. **资产引用自检。** 文档里每个相对图片/附件路径都要真实存在。压缩、转码、改扩展名之后必须重跑。
6. **源材料的错要标注，不许照抄。** 手写稿、幻灯片、平台页面常有笔误（写错指数、抄错一个数、答案串行）。发现就写勘误块，说明"原文如此，按…应为…"，**不静默改正也不照搬**。

## Workflow: 配套程序

一份文档配一个同名程序（`03_xxx.md` ↔ `03_xxx.c`），这是本机学习仓库的既有惯例。

```c
/* 只增不删的加法：新函数放末尾，main 里追加一次调用 */
static void DemoNewCase(void) { /* 新例题的数据与输出 */ }

int main(void) {
    DemoA(); DemoB();          /* 既有演示，一行不动 */
    DemoNewCase();             /* 只在末尾追加 */
    return 0;
}
```

编译与验证：

```bash
gcc -Wall -Wextra -std=c11 -o "D:/workbuddy-envs/tmp/demo.exe" "03_xxx.c" && \
  "D:/workbuddy-envs/tmp/demo.exe"
```

零警告才算过；旧演示的输出必须与文档里原有输出块一致。

## Workflow: 输出对账

在文档里给每个输出块加标记（标记紧挨在围栏块上方）：

````markdown
<!-- verify: "D:/workbuddy-envs/tmp/demo.exe" -->
```text
v0 -> v2 : 10
v0 -> v4 : 30
```
````

然后：

```bash
"D:/workbuddy-envs/py313/Scripts/python.exe" \
  "D:/workbuddy-skills/deliverable-reconcile/scripts/reconcile.py" outputs "作业/01_第1章_xxx.md"
```

退出码 0 = 全部行都能在真实 stdout 里找到；1 = 有行对不上（**改文档，不改程序**，除非程序本身算错）；2 = 命令跑不起来。

`--cwd` 可指定运行目录（默认文档所在目录）。

## Workflow: 链接自检

```bash
"D:/workbuddy-envs/py313/Scripts/python.exe" \
  "D:/workbuddy-skills/deliverable-reconcile/scripts/reconcile.py" links "作业" --ext md
```

`links` 接受单个文档或整个目录；只查相对路径（`http(s)://`、`mailto:`、纯锚点跳过），`%20` 会解码后再找。退出码 1 表示有断链。

## Windows 下读脚本输出与拼 PowerShell 命令的六个固定坑

`reconcile.py outputs` 判 miss 之前，先排除**读法/编码**造成的假警报——下面每条都长得像"文件坏了 / 程序算错了"：

| 症状 | 真实原因 | 做法 |
|---|---|---|
| PowerShell `>` 重定向写出的文件按 UTF-8 读，逐行比对全 miss（6 个块「12/7/9 行全缺」） | `>` / `Out-File` 默认写 **UTF-16LE**（文件头 `FF FE`，字符间夹 `\x00`） | 先看前两字节；读时 `encoding="utf-16"`，或写时改 `Out-File -Encoding utf8` / 直接管道捕获 |
| 抓子进程 stdout 中文乱码（GBK） | 控制台代码页/原生输出编码不是 UTF-8 | 给子进程设 `PYTHONIOENCODING=utf-8`；pwsh 端设 `[Console]::OutputEncoding` |
| `~$xxx.doc` 在双引号里变成 `~.doc`；`"..._第$_套.docx"` 少字 | 双引号里 `$xxx`、`$_套` 被当变量展开成空串 | 路径/模板一律单引号；要插变量就写 `${_}` |
| `New-Item` 遇到带 `[ ]` 的路径报错或建错位置 | `-Path` 按通配符解析 | 用 `-LiteralPath` |
| git 往 stderr 写一行就报 `NativeCommandError`，被当失败 | PowerShell 把原生命令 stderr 当错误流 | 看 `$LASTEXITCODE` 判成败，别只看红字；必要时 `cmd /c` 或 `2>&1` |
| 脚本写回 md 后 `git diff` 满屏 `LF will be replaced by CRLF` | Windows Python `open(..., "w")` 默认 CRLF | 写回统一 `newline="\n"` |

判据：报输出不一致时先确认两侧同一编码、不是 UTF-16 夹 NUL、不是 GBK 乱码，再改文档；问题在 Windows、PowerShell 读/写/拼命令时就不属于文档内容错。

## 收尾清单

| 检查 | 命令 | 通过标准 |
|---|---|---|
| 程序编译 | `gcc -Wall -Wextra -std=c11` | 0 警告 |
| 旧输出未变 | 人工对比 / `git diff` 文档输出块 | 无意外差异 |
| 输出对账 | `reconcile.py outputs` | 退出码 0 |
| 链接完整 | `reconcile.py links` | 退出码 0 |
| 源材料笔误 | 人工 | 每处都有勘误块 |

## 反模式

| 不要做 | 原因 |
|---|---|
| 先写文档结论，再补程序"凑"输出 | 程序会暴露你算错了，顺序反了必然返工 |
| 为了加新演示改老函数 | 旧结论的语义被悄悄改掉，文档与程序同时错 |
| 输出块里删掉中间过程只留结果 | 逐行比对会失败，且读者无法复现 |
| 带着 `warning: unused variable` 交付 | 警告里常藏着真 bug |
| 压缩图片后不重跑链接检查 | 扩展名变了，GitHub 上就是裂图 |
| 看到源材料写错就静默改掉 | 读者对不上原文，也无法判断是你抄错还是原稿错 |
| 只跑 `outputs` 不跑 `links` | 两类错误互不覆盖 |
| 把 UTF-16LE 文件按 UTF-8 读出来的全行 miss 当内容不一致 | 那是重定向编码（`FF FE`），不是文档抄错；照着改稿只会整篇白改 |
| 在 PowerShell 双引号里拼 `~$` 或 `$_套` 这类文件名 | `$` 开头被当变量展开成空串，路径悄悄变样、找错文件 |
