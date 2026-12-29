# 编码与结构硬性规范（Course Study Kit）

本文件规定"逐知识点代码文件"与"目录结构"必须满足的约束。任何语言课程都可参照，
以下以默认的 **C 语言（C11）** 为参考实现。

## 一、语言纯净性（最关键）
- **纯 C11**。禁止使用 C++ 特性：`&` 引用、`class`、`cout`/`cin`、函数重载、默认参数、`vector`/`string` 等 STL。
- 需要"返回多个值 / 修改外部变量"时，一律用**指针参数**实现（如 `Status InitList(SqList *L)`）。
- 编译命令（C）：`gcc -Wall -Wextra -std=c11 文件.c -o /tmp/out` 应**0 警告 0 错误**。
- 若用户工程原文件含 C++ 引用等错误：先备份到 `备份_原始代码/`，再改写为纯 C，**不覆盖原文件逻辑**。

## 二、文件自包含与可运行
- 每个 `.c` 顶部自带本文件所需宏定义：
  ```c
  #include <stdio.h>
  #include <stdlib.h>
  typedef int Status;
  #define OK 1
  #define ERROR 0
  #define TRUE 1
  #define FALSE 0
  #define OVERFLOW -2
  ```
- 每个 `.c` 自带所需结构体定义（如 `typedef struct {...} SqList;`）。
- 每个 `.c` 必须含 `int main()`，用构造好的示例数据演示算法主流程，运行无崩溃、无野指针。

## 三、命名与风格
- 变量名、类型名**贴近教材**（如 `SqList`、`LinkList`、`SString`、`BiTree`、`MGraph`、`ALGraph`）。
- 算法函数名与教材原型一致：`InitList`、`GetElem`、`LocateElem`、`StrIndex_KMP`、`get_next`、`nextval`。
- 宏与常量全大写：`OK`/`ERROR`/`MAXSIZE`/`MAXSTRLEN`；不得大小写混用（`Length` vs `length` 二选一）。
- 文件名：`N.M_知识点_英文名.c`（如 `2.1_顺序表_SqList.c`、`4.3_串的模式匹配_KMP.c`）。

## 四、注释规范
- 每个函数上方中文注释说明：**功能、参数含义、返回值逻辑**。
- 关键步骤行内注释解释"为什么"（如 KMP 中 `i` 不回退的原因）。
- 注释用 `//` 或 `/* */` 均可，但需统一；不写无意义注释。

## 五、数据结构具体约定（C 参考）
- **顺序串 SString**：`typedef unsigned char SString[MAXSTRLEN+1];`，`s[0]` 存长度，字符从 `s[1]` 起。
- **循环队列**：牺牲一个单元判满。`空：f==r`；`满：(r+1)%m==f`；`长度：(r-f+m)%m`。
- **KMP**：`next[j]` = 最长相等真前后缀长度 + 1；提供 `get_next` 与 `nextval` 优化；主串指针 `i` 永不回退。
- **栈/队列**：`SqStack` 用 `base/top` 指针；`LinkQueue` 含 `front/rear` 指针。
- **二叉树**：`BiTree` 左右孩子指针；线索二叉树用 `ltag/rtag` 区分指针/线索。
- **图**：邻接矩阵 `MGraph`（二维数组 + 顶点数 + 边数）；邻接表 `ALGraph`（头结点 + 边结点）。
- **查找**：折半查找循环不变量；BST 递归插入；AVL 四种旋转；哈希开放定址法。
- **排序**：各算法实现需保证正确；堆排序用大顶堆；归并需辅助数组。

## 六、目录结构约束
- 章节文件夹**同级**：`第N章_章节名/`，不得把某章嵌套进另一章（如第 2、4 章平级）。
- 代码与讲解 `.md` 成对放在章节文件夹内。
- 每章 `第N章_例题与考法解析.md` 放**章节文件夹内**，不放 `学习资料/` 根目录。
- 整合文档放 `学习资料/`；旧的范围版（如"第1-4章"）在生成全书版后删除。
- 原始工程备份到 `备份_原始代码/`（仅当存在需保留的原文件时）。

## 七、Mermaid 图示约定
- 知识点结构/关系用 `graph` 或 `flowchart`；章节总览用 `mindmap`；流程用 `flowchart`。
- 图表需能渲染（合法语法），不放无法解析的伪图。
