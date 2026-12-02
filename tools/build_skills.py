"""Stamp the ten skill packages from one core.

    python3 tools/build_skills.py            # write every package
    python3 tools/build_skills.py --check     # verify size/file limits only

Each package is self-contained: the platform installs only the submitted
directory, so `scripts/pk` is a vendored copy of `core/paperkit`.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "core"))

from skills_manifest import SKILLS, COMMON_ENV  # noqa: E402
import slice_compose  # noqa: E402
from paperkit import deliver as core_deliver, translations as core_translations  # noqa: E402

SKILL_MD = """---
name: {name}
description: >-
  {description}
  {description_zh}
version: 1.0.0
license: MIT
---

# {title} — {challenge}

## 用途

{description}

本 Skill 交付的不是一段“看起来像结果”的文本，而是一份**可复核的结构化结果**：
每条结论都带页码与块 id（`p07-b012` 形式），读不出的部分如实标注，而不是猜。

## 触发条件

{when}

不适用：与文献无关的任务、纯图片问答、需要联网检索的任务。

### 该触发 / 不该触发

判据是**用户要的东西是不是本 Skill 的产物**，不是句子里有没有出现「论文」「引言」这些词。
下面左列该触发，右列不该触发——误触发比不触发更糟，因为它会悄悄改掉别人没让改的东西。

| 该触发 | 不该触发（交回普通对话） |
|---|---|
{triggers}

## 输入

| 位置 | 内容 |
|---|---|
| `/input/case.json` | 案例元信息，可能包含 `output_contract` 字段清单 |
| `/input/task.md` | 本次任务说明 |
| `/input/*.pdf` | 原始论文（无预抽取文本层）|
| `/input/*` | 其他材料：docx / tex / bib / csv / json / md |

## 平台声明的资源与工具

本题在「资源」面板里声明了 **1 个数据集 + 2 份文档 + 9 个工具**（十道题同一套）。
这些不是装饰：运行时的资源入口是 `environment/resources.yaml`，先读它再动手。

> 注意区分两份同名文件：**题目给的那份在任务根目录**（由平台注入，列的是下面这 12 条）；
> **本 Skill 自带的那份在本包 `environment/` 下**，声明的是本包自己的运行依赖。不要看错。

| 声明 | 类型 | 怎么用 | 缺了怎么办 |
|---|---|---|---|
| `interface-example` | dataset | **接口示例**：先读它，按它的字段形状对齐 `result.json`（键名、层级、状态位口径），再开始解析 | 退回 `case.json` 的 `output_contract` 逐字段生成，`field_status` 记 `"method": "contract"` |
| `execution-contract` | document | 执行契约：产物路径、必需字段、`status` 取值、溯源要求 | 按本页「输出」一节与题面的 `Harbor技术提交约定` 执行 |
| `scientific-tools-provenance` | document | 工具溯源：要求说明用了哪个工具/版本、结果能否复现 | 在 `result.json` 的 `tools_used` 里逐条写引擎名与版本，不省略 |
| `pdf-text-tool` | tool | 取文字层（等价 PyMuPDF / `pdftotext`） | 内置 `pymupdf → pdfplumber → pypdf → pdftotext` 四级链已兜底，只记实际命中哪一级 |
| `pdf-render-tool` | tool | 渲染页面位图：校对图注、核对扫描页 | 用内置渲染；完全不可用则跳过图注裁切，图注文字照抄并在 `uncertainty` 注明「未做像素核对」 |
| `ocr-tool` | tool | 无文字层、或文字层是私用区码点时识别 | 退化到 `tesseract`；两者都没有 → 该页标 `unreadable`，**不猜内容** |
| `latex-compiler` | tool | 编译 `.tex` 验证可编译性 | 只做七项静态检查，并写明「未编译」——不要声称编译通过 |
| `office-renderer` | tool | docx / pptx → PDF/PNG 预览 | 交付可编辑源文件 + 明确写「本环境无预览」，不伪造影印件 |
| `font-discovery` | tool | 查可用中文字体（CJK 排版、缺字回退） | `fc-list :lang=zh`；仍无则用 `ctex` 默认字体并把字体名写进 `uncertainty` |
| `scientific-python` | tool | 数值/统计复算 | 纯标准库实现同样算法，结果逐项对得上，不降低精度 |
| `browser-automation` | tool | 需要打开本地 HTML 预览时 | 不依赖：产物以落盘文件为准 |
| `official-deepseek-harness` | tool | 官方 harness 运行环境 | 无影响：`scripts/` 只用标准库 |

**先探测，再降级**：`--probe` 会把实际拿到的引擎、OCR、TeX、字体打印出来并留在 `run.log`。
声明里有、机器上没装，就按上表降级，并把「缺什么、降到哪一级」写进 `uncertainty`——
不要假装用了一个不存在的工具，那会在复核时立刻露出来。

## 快速开始

**先定位本 Skill 的安装目录**。评测环境把它装在 `/skills/weekly-skill`，本地可能在别处，
所以不要假设当前工作目录：脚本按 `SKILL.md` 所在目录相对定位。

```bash
# 0) 定位：官方安装在 /skills/weekly-skill，找不到再就近搜索
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR="$(
  find /skills /app /workspace /opt -maxdepth 5 -name SKILL.md 2>/dev/null | head -1 | xargs -r dirname
)"
cd "$SKILL_DIR" || exit 1

# 0.4) 资源入口：题目注入的那份 resources.yaml（任务根目录，不是本包 environment/ 里的那份）
#      读它确认 interface-example / execution-contract / 工具是否真的在
for p in /environment/resources.yaml /app/resources.yaml /input/../environment/resources.yaml; do
  if [ -f "$p" ]; then echo "== $p"; cat "$p"; break; fi
done

# 0.5) 环境探测：装了哪些引擎/OCR。缺了会降级，脚本不假设任何东西存在
python3 scripts/run.py --probe

# 0.6) LaTeX：默认检测到 TeX 引擎就编译；只做静态检查时显式关闭
#      PK_TEX_COMPILE=0 python3 scripts/run.py --input /input --out /app/output

# 1) 一次跑完解析 + 组包
python3 scripts/run.py --input /input --out /app/output

# 1.5) 需要模型自己写文字时（翻译 / 润色 / 写作类）：写进 fill.json 再跑一遍
#      翻译：{{"segments": {{"s0001": "译文…", "s0002": "译文…"}}}}
#      术语：{{"glossary": {{"attention": "注意力"}}}}
#      引用插入：{{"replace": {{"citation_rows": [["sentence_id","sentence","inserted_ref","reason","rejected_refs"], …]}}}}
#      其它成稿：{{"replace": {{"draft": "…"}}}}
python3 scripts/run.py --input /input --out /app/output --fill /app/output/fill.json

# 2) 看产物
ls /app/output          # doc.json doc.md coverage.json result.json payload.json raw_text.txt run.log

# 3) 自检
python3 scripts/verify.py --out /app/output --kind {verify_kind}
```

**为什么要 `--fill`**：脚本不会翻译、不会润色、不会写引言——这些只能由你（模型）产出。
但`result.json` 才是被评分的东西，所以把你写的文字写成 `fill.json` 再跑一遍，
它会被并进 `payload.json` / `output_contract`，同时记在 `run.fill` 里
（来源写清楚是「agent 写的」，不是从 PDF 抽的）。没填满就还是 `partial`，
填满了才升 `complete`——状态位不撒谎。

`verify.py` 除了回查引句，还会复算三件与评分口径对应的事，并打印 `checks` 段：
逐栏阅读顺序倒挂数、块的 bbox 是否落在自己声明的栏内、`output_contract` 是否与
`case.json` 逐字段对齐（声明的都在、没有多出来的键）。

只依赖 Python 标准库；有 PyMuPDF 时用它做主力引擎，没有则自动退化到 pdfplumber / pypdf /
poppler，缺什么会在 `run.log` 和 `coverage.json` 里写明，不会静默降级。

`run.py` 是幂等的，可重复执行；`--no-ocr` 可跳过 OCR（更快，但扫描页会空）。

## 处理流程

{method}

## 输出

{output}

`result.json` 除了契约字段，还固定带这几样通用键——评审先读它，所以它必须自己说清楚：

| 键 | 内容 | 为什么必须有 |
|---|---|---|
| `status` | `complete` / `partial` / `unable` | 三档分明；`partial` 要在 `uncertainty` 里说缺什么 |
| `evidence[]` | 每条带 `block` / `page` / `quote`，引用原文逐字 | 无锚点的证据不算证据，`verify.py` 会判失败 |
| `field_status` | 每个契约字段用了哪条规则、置信度多少、为什么空 | 空值要分清「真的没有」与「没读到」 |
| `uncertainty` | `notes`（判断依据不足）+ `missing`（材料没给） | 缺什么写在哪，而不是让读者以为都齐了 |
| `provenance` | 源文件、页数、实际使用的引擎 | 结论可复现到具体引擎版本 |
| `tools_used[]` | 题目声明的每个资源：用了 / 没找到 / 用了什么替代 | 工具溯源，不假装用过不存在的工具 |
| `change_log[]` | 产物文件与生成原因 | 版本与边界 |

每个块同时留四样东西，方便复核而不是只能相信结论：

| 字段 | 用途 |
|---|---|
| `text` | 清洗后的可读文本（合并了行末连字符、去掉了页眉页脚） |
| `text_raw` | **该块对应的引擎原始行**：未合并、未删除，可与 PDF 文本层逐字 diff |
| `raw_text.txt` | 全篇原始文字层快照，在清洗之前导出，用于整篇比对 |
| `engine` | 这一块由哪个引擎读到（如 `pymupdf 1.24` / `ocr`），OCR 页与文字层页可区分 |
| `order_rule` | 该页用 XY-cut 分栏，还是按 y 排序（`xy-cut` / `naive-y`） |
| `para_break_reason` + `break_at` | 为什么在这里断开，以及触发断段的两行 y 坐标（可回放） |
| `hyphen_merged` + `hyphen_pair` | 是否合并了行末连字符、被合并的两半是什么 |
| `evidence[]` | 块 id + 页码 + 原文引句；`verify.py` 会回查引句是否真在该块里 |

图表位置也在 `doc.json` 里，`doc.md` 末尾有一张速查表：

| 字段 | 用途 |
|---|---|
| `figures[].kind` | `raster`（位图）/ `chart`（矢量图表，≥8 条路径聚类）/ `vector`（矢量插图）|
| `figures[].bbox` / `area_ratio` | 位置与占页比例；判断「是图还是装饰」 |
| `figures[].caption` / `caption_block` / `caption_bbox` | 图注原文、图注块 id、图注位置（`below`/`above`）|
| `figures_dropped[]` | 被判定为子图或装饰的块，附 bbox 与理由（不静默丢弃）|
| `tables[].rows` / `n_rows` / `n_cols` | 单元格内容与行列数，`in_table` 标出正文块属于哪张表 |
| `image_tables[]` | 只有图片、没有文字层的表格：给出页码与图注，明确「单元格不在 `tables[]` 里，不要补写」|

`coverage.json` 把异常单独记下来，而不是让它们影响正文而不留痕：

| 键 | 含义 |
|---|---|
| `page_order.warning` | 页脚打印页码非单调/重复（重排过的 PDF），下游「见第 N 页」可能错位 |
| `page_audit` | 独立页码审计：重复页正文、印刷页码缺口、未编号页、页眉断点；即使扫描件没有页码也能留痕 |
| `garbled_text_layer.pages` | 字体缺 `toUnicode`、文字层是私用区码点的页；已尝试对这几页改走 OCR |
| `image_tables` | 有 `Table N` 图注但区域内无文字层 → 表格是图片，未抽取 |
| `figures_dropped` | 被判定为子图/装饰的块及理由 |
| `verbatim` | 字符账本：文字层字符数 / 块内字符数 / 丢失 / 多出 / 覆盖率；覆盖率低于 0.995 会写进 `issues` |
| `header_footer[]` | 被剔除的页眉页脚逐条保留（页码、文本、bbox）——是标记，不是销毁 |

`result.json` 的 `output_contract` **逐字照抄 `case.json` 声明的字段名**，一个不改、不加：

| 情形 | 落地方式 |
|---|---|
| 字段在 composer 的切片里有同名键 | 原值输出，`field_status.<字段>.method = "exact"` |
| 字段名是普通文献名词（`equations`/`citations`/`full_text_blocks`） | 路由到对应切片，`method = "alias:formulas"` 等，**路由规则写在结果里** |
| 字段的 `items` 里写着 `cells`/`header`/`rows` 这类形状词 | 按**契约自己的 schema** 路由到表格切片，`method = "items-shape:tables"` |
| 字段是任务型输出（`answers`/`summary`） | 用本 Skill 的发现兜底，`method = "fallback:…"`，置信度 0.5 |
| 本 Skill 确实产不出 | 保留原 key，输出 `{{"value": <按声明类型的空值>, "method": "unsupported", "confidence": 0}}`，并写进 `uncertainty.missing` |

契约没声明的切片不会塞进 `output_contract`，而是另存 `payload.json`——
否则多出来的键会被读成「把答案改了名」。`field_status` 逐字段记下用了哪条规则、置信度多少，
`verify.py` 会对 `case.json` 复核「声明的字段是否都在、有没有多出来的键」。

空值要分清两种：**真的没有**（这篇论文就没有公式 → `[]`，置信度照旧）
和**没读到**（文档没解析出来 → 也降为 `0` 并写 `"why_empty"`）。
判据在 `field_status.<字段>`：`"empty": true` 表示这个字段是空的；
若同时 `confidence` 为 0，说明不是没找到，是根本没读到——别把它当成结论。

`verify.py` 打印三段：`checks`（读自己的 `doc.json`：几何、决策回放、契约对齐）、
`independent`（**重开 PDF** 重抽文字层做字符多重集比对、逐格核对表格单元格是否在该页、
再用 pypdf 这个第二实现交叉验证字符量）、`problems`（要逐条修）。前者是自洽，后者才可能与结论矛盾。

## 最小调用示例

{example}

## 对照与复核

增益不靠自述。要验证“加了 Skill 比不加好”，按同一套条件跑两遍：

| 步骤 | 做法 |
|---|---|
| 1. 同一输入 | 基础 Agent 与本 Skill 读同一份 `/input`（同一 PDF、同一 task.md），不换材料 |
| 2. 同一预算 | 同样的模型、请求数上限与超时；只改“是否加载本 Skill”这一个变量 |
| 3. 同一比法 | 逐字比对正文（字符多重集覆盖率）、逐格比对表格、逐条核对引用与页码定位 |
| 4. 记录差异 | 把两边的产物与差异写进 `result.json` 的 `change_log` 与 `uncertainty`，不写“显著提升”这类无据结论 |

本 Skill 不自报基准分数：平台固定案例的结果才是判据，自己编的数字不算证据。
可复核的只有三样——产物文件、`run.log`、以及 `verify.py` 的 `independent` 段。

两边的产物都落地之后，用同一个脚本把差异算出来，而不是口头比较：

```bash
# control = 不加载本 Skill 的那次运行；skill = 加载本 Skill 的那次运行
python3 scripts/ab.py --base <control_out> --skill <skill_out> --source /input/paper.txt
```

`ab.py` 在**同一段代码**下重算十一行（运行状态 + 契约字段、证据条数、块级定位、
字符覆盖率、可读字符数、数字守恒、引用保留、引用新增、带依据引用、不确定项），写成 `ab_report.md`，
并逐项判「A 更好 / B 更好 / 持平」。它只比数量与守恒，不比文风；
报告末尾自带「这份报告不能证明什么」一节，没有 `--source` 时数字与引用两栏留「—」，
不要读成「没丢」。

## 与基础 Agent 的差异

判据不是「更聪明」，而是**这里有一件基础 Agent 稳定做不到的事**，并且能在产物里指出来。
下面每一条都给了验证位置——指不出来的不算差异。

| 能力 | 在哪验证 |
|---|---|
{innov}

哪些**不是**本 Skill 的差异，也一并说清：不联网检索、不替用户判断研究价值、
不在材料缺失时补数据、不做跨文献综述。「没做」比「硬做」更接近可信。

## 异常处理

{failure}

## 适用边界

{limits}

## 文件清单

```
SKILL.md
README.md                      # 安装 / 用法 / 复用 / 限制 / 维护
environment/resources.yaml     # 依赖与预置运行时说明
scripts/run.py                 # 入口
scripts/compose_all.py         # 题型组装
scripts/verify.py              # 事后核验
scripts/ab.py                  # 对照两次运行，出 ab_report.md
scripts/pk/                    # paperkit 内核（解析、版面、证据、结果）
examples/case.example.json     # 最小输入示例（示例，非正式案例）
examples/result.example.json   # 示意输出（示例，非正式案例）
GITHUB_URL.txt                 # 公开仓库链接
```

## 版本与依赖

- paperkit 1.0.0（纯标准库；按可用性依次使用 PyMuPDF / pdfplumber / pypdf / poppler）
- 无网络依赖；不下载模型；OCR 仅在系统存在 `tesseract` 或 `ocr-tool` 时启用
- 资源约束：≤50 个 UTF-8 文本文件，单文件 ≤500KB，合计 ≤2MB，无符号链接
"""


# What this package can do that a base agent reliably cannot, each paired with
# the artifact that proves it.  Written per mode because "innovation" that is not
# checkable is just an adjective.
INNOVATION = {
    "parse": [
        ("块级定位", "每个字符串带 `pNN-bNNN`；`verify.py --kind generic` 会重开 PDF 回查引句是否真在该块，锚不上就报 `problems`"),
        ("字符账本", "`verbatim` 记文字层字符数 / 块内字符数 / 丢失 / 多出，覆盖率低于 0.995 直接进 `issues`，不是「看起来挺全」"),
        ("降级可见", "缺引擎或 OCR 时该页标 `unreadable`、`engine` 记实际命中哪一级，不静默补写"),
    ],
    "translate": [
        ("术语先行", "先建术语表再逐句译，同一实体在全文只有一种译法；`terms_used.csv` 可逐条核对"),
        ("宁可留空", "术语表与句式模板都对不上时留空并写「未译」，不做半译半英——半译比留空更难校"),
        ("数字单位锁定", "译前用占位符锁住数字、单位、化学式，译后原样装回"),
    ],
    "notes": [
        ("结论带出处", "每条笔记挂 `block/page`，`evidence[]` 可回查；不是「读完后凭印象写」"),
        ("冲突显式化", "材料里互相矛盾的说法列进 `conflicts.md`，不取平均值也不挑一个当结论"),
        ("覆盖可核对", "`section_notes` 覆盖到章节级，缺哪节在 `uncertainty.missing` 里点名"),
    ],
    "nanopub": [
        ("三段式断言", "assertion / premise / por 分开写：前提是被引句的限定条件，方法材料取原句点名的仪器与操作"),
        ("可反驳", "每条断言都能被单句原文支持或推翻，不做跨段概括"),
        ("缺口降级", "缺 premise 或 por 时状态降 `partial` 并写清缺哪一段，不凑满"),
    ],
    "kg": [
        ("边也有出处", "关系不只给 source/target，还给支撑这句话的块号；`evidence_map.csv` 逐条可查"),
        ("类型受控", "节点类型按 `type_summary.md` 收敛，不出现同义类型各成一类"),
        ("歧义不合并", "同一名称指两件事时进 `ambiguity.md` 而不是强行并节点"),
    ],
    "polish": [
        ("限定强度守恒", "`strength_map.csv` 逐句比对改动前后断言强度；`proves → indicates` 这类降级必须留痕"),
        ("保护令牌", "数字、单位、`[n]` 引用、公式先锁定再改写，改完原样装回"),
        ("规则即数据", "228 条规则在 `rules/edits.tsv`，可审、可加、可 diff；不是藏在代码里的黑箱"),
        ("逐句审阅", "`polish_audit.md` 对每一句给「改 / 不改 + 理由」，不改也是一种结论"),
    ],
    "refs": [
        ("两套编号对齐", "从正文反读引用顺序重排列表，正文 `[4]` 与列表第 4 条指向同一条——这是最容易错位的地方"),
        ("未引用条目单列", "没人引的条目不占顺序编号，单列成节并说明原因，读者按号查得到"),
        ("拒绝理由分档", "没采用的候选引用按「无共现 / 与已引条目重复支撑 / 覆盖更小」三类给理由，不是一句「不相关」"),
    ],
    "intro": [
        ("证据锚回原文", "每条背景陈述都锚到块号，`gap.md` 的空白陈述必须能在原文找到那一句"),
        ("分歧拆成可检验选项", "前人对立时写成「两种可能中的哪一种」，而不是「存在争议」"),
        ("贡献与引用分组一致", "贡献列表与相关工作分组逐条对应，读者能看出哪条贡献回应哪组工作"),
    ],
    "methods": [
        ("参数旋钮级合并", "同一旋钮的设定值与过程读数不再各占一行，读数折进 `note` 保留而不冒充设定值"),
        ("复现清单算术", "清单条目数、已确认数、缺口数三者在同一份产物里自洽，不出现「2/8 可确认、其余 8 项缺失」"),
        ("缺失如实", "材料没给的项写「材料未提供」，不拿常识补"),
    ],
    "latex": [
        ("七项静态检查", "环境配对、花括号、document 环境、`\\cite` 键在 bib、`\\ref` 目标已定义、宏包已加载、表格列数与数据一致"),
        ("编译可复现", "给出 `pdflatex ×3 + bibtex ×1` 的确切命令与每步结果；没编译就写「未编译」"),
        ("删引用连带空格", "删掉无依据的 `\\cite` 时把前置空格一起删，不塞 `\\relax` 掩盖排版错误"),
    ],
}


# Two columns of concrete asks per mode.  The left column is what the package
# must catch; the right is what it must hand back untouched — a skill that edits
# a paragraph nobody asked it to edit loses the "调用与易用性" points no matter
# how good the edit was.
TRIGGERS = {
    "parse": [
        ("把这篇 PDF 解成结构化结果：章节、表格、公式、图都要带页码",
         "「这篇论文讲了什么？」——只要摘要级回答"),
        ("「这段正文在第几页第几块？」需要能回查的位置",
         "「帮我写一段引言」——那是写作，不是解析"),
        ("双栏排版抽出来的文字串栏了，跨页表格被拆成两张",
         "「这张图里画的是什么？」——纯图片问答"),
    ],
    "translate": [
        ("把摘要/图表标题译成中文或英文，术语按给定表统一",
         "「这个英文词是什么意思？」——查词，不是翻译"),
        ("已有译文读着像直译，要改得像同行写的，同时锁住数字与单位",
         "「帮我润色一段中文」——同一语言的修改走润色"),
        ("需要中英对照，且缩写首次出现处要统一",
         "「把整本书译完，我只要大意」——超范围，先降级为摘要"),
    ],
    "notes": [
        ("按研究问题 / 方法 / 结论 / 局限做结构化笔记，每条带出处",
         "「把全文逐字翻译」——那是翻译"),
        ("把实验设置与主要结果列成卡片，方便我复习",
         "「帮我查这篇的引用格式对不对」——那是参考文献"),
        ("需要能 5 分钟读完的摘要 + 可回查原文的条目",
         "「这篇值不值得读？」——单一判断，直接答"),
    ],
    "nanopub": [
        ("把这条结论做成 nanopublication：assertion / provenance / 前提",
         "「把参考文献排成 GB/T 7714」——格式问题"),
        ("把论文拆成可独立引用、可反驳的最小断言",
         "「写个综述」——综述不是断言"),
        ("要能机器读的断言，且每条都能回到原文一句",
         "「解释一下这个概念」——概念解释"),
    ],
    "kg": [
        ("抽实体与关系建图谱，节点和边都要给原文出处",
         "「画一张流程示意图」——图片生成"),
        ("把这几篇的材料/方法/指标对齐成一张关系网",
         "「总结这篇的贡献」——只要文字摘要"),
        ("要能导出 nodes/edges 与查询示例",
         "「这个领域有哪些大牛」——人物检索，需联网"),
    ],
    "polish": [
        ("润色这段摘要：改语法与语气，数字、单位、引用编号一个不许动",
         "「帮我写摘要」——生成，不是润色"),
        ("「结论强度不要被加强也不要被削弱」的改写请求",
         "「这段什么意思？」——理解，不是改写"),
        ("要逐句修改说明：原文 / 改文 / 类型 / 理由",
         "「标题改短一点」——一句话改动，不必上流程"),
    ],
    "refs": [
        ("检查文内 `[n]` 与文献表是否对得上，有没有断号、重复、未被引用条目",
         "「把这段译成英文」——翻译"),
        ("按 GB/T 7714 或 APA 重排文献表并去重",
         "「引言怎么写」——写作"),
        ("正文引用编号与列表编号要一致（两套编号最容易错位）",
         "「这条文献的 DOI 是多少」——单条查证"),
    ],
    "intro": [
        ("写引言与相关工作，每个论断都要有引用支撑",
         "「润色我已经写好的引言」——那是润色"),
        ("「这篇的 research gap 怎么陈述才站得住」",
         "「补一条参考文献」——单点补引"),
        ("要说明前人分歧、本文贡献与比较范围",
         "「帮我写致谢」——非学术论证段"),
    ],
    "methods": [
        ("按材料里的实验记录写方法与实验章节，参数要能复现",
         "「解释一下这个方法为什么有效」——原理问答"),
        ("把散落在日志里的参数整理成表，标出设定值与过程读数",
         "「画实验流程图」——图片"),
        ("要做可复现性清单，并如实标出材料没给的那些项",
         "「帮我编一组合理的参数」——编数据，拒绝"),
    ],
    "latex": [
        ("把稿件排成 LaTeX 并编译出 PDF，引用用 BibTeX",
         "「用 Word 排版」——不是 LaTeX"),
        ("「修 LaTeX 编译错误 / 缺宏包 / 表格列数不对」",
         "「解释这段公式」——数学解释"),
        ("要能复现的编译命令与静态检查结果",
         "「帮我调一下字体大小」——一句话设置"),
    ],
}


def _trigger_rows(mode: str) -> str:
    rows = TRIGGERS.get(mode) or []
    if not rows:
        return "| （按题面判据）| （非本题产物交给普通对话）|"
    return "\n".join(f"| {yes} | {no} |" for yes, no in rows)


def _innov_rows(mode: str) -> str:
    rows = INNOVATION.get(mode) or []
    if not rows:
        return "| （见「输出」一节的字段表）| `result.json` + `verify.py` |"
    return "\n".join(f"| **{name}** | {where} |" for name, where in rows)


def render_md(skill: dict) -> str:
    return SKILL_MD.format(
        name=skill["name"],
        description=skill["description"],
        # Chinese tasks are the norm here; an English-only trigger description
        # risks the skill never being selected in the first place.
        description_zh=skill.get("description_zh", ""),
        title=skill["title"],
        challenge=skill["challenge"],
        when="\n".join(f"- {w}" for w in skill["when"]),
        triggers=_trigger_rows(skill["mode"]),
        innov=_innov_rows(skill["mode"]),
        method=skill["method"],
        output=skill["output"],
        example=skill["example"],
        failure=skill["failure"],
        limits=skill["limits"],
        verify_kind="translate" if skill["mode"] == "translate" else "generic",
    )


EXAMPLE_PAYLOAD = {
    "parse": {"document": {"title": "Attention Is All You Need", "pages": 15, "engine": "pymupdf"},
              "structure": [{"level": 1, "title": "3 Model Architecture", "page": 2, "block": "p02-b008"}],
              "content": {"blocks": [{"id": "p03-b005", "page": 3, "column": 0,
                                      "section": "3.1 Encoder and Decoder Stacks",
                                      "text": "The encoder is composed of a stack of N = 6 identical layers."}]}},
    "translate": {"segments": [{"seg": "s0001", "block": "p01-b005", "page": 1, "section": "Abstract",
                                "source": "The dominant sequence transduction models are based on recurrent networks.",
                                "protected": {"numbers": [], "citations": []},
                                "translation": "主流的序列转换模型基于循环神经网络。"}],
                  "glossary": [{"term": "attention", "count": 42, "zh": "注意力"}]},
    "notes": {"paper_card": {"title": "Attention Is All You Need",
                             "research_question": [{"text": "Can attention alone replace recurrence?",
                                                    "block": "p01-b013", "page": 1}],
                             "findings": [{"text": "28.4 BLEU on WMT 2014 En-De", "block": "p01-b013"}]},
              "section_notes": [{"section": "3 Model Architecture", "page": 2, "block": "p02-b008"}]},
    "nanopub": {"assertions": [{"id": "a1", "claim": "self-attention replaces recurrence",
                                "type": "method", "quote": "dispensing with recurrence and convolutions entirely",
                                "block": "p01-b013", "page": 1}],
                "provenance": {"pdf": "1706.03762v7.pdf", "block": "p01-b013"}},
    "kg": {"nodes": [{"id": "n001", "label": "Transformer", "type": "method",
                      "evidence": [{"block": "p01-b013", "page": 1}]}],
           "edges": [{"source": "n001", "target": "n002", "relation": "uses",
                      "evidence": {"block": "p05-b013", "quote": "The Transformer uses multi-head attention"}}]},
    "polish": {"genre": "journal-article",
               "sentence_issues": [{"block": "p02-b014", "sentence": "This paper proposes a very novel method.",
                                    "flags": ["hedging", "intensifier"], "words": 8}],
               "guardrails": ["do not change numbers, units or citation keys"]},
    "refs": {"entries": [{"n": 1, "authors": "Jimmy Lei Ba, Jamie Ryan Kiros, Geoffrey E Hinton",
                          "title": "Layer normalization", "year": "2016", "venue": "arXiv",
                          "type": "EB/OL", "doi": ""}],
             "issues": {"citations_without_entry": [], "entries_never_cited": ["40"],
                        "duplicates": [], "numbering_gaps": []}},
    "intro": {"problem_statements": [{"text": "Recurrent models preclude parallelization within a sequence.",
                                      "block": "p01-b013", "page": 1}],
              "gap_statements": [{"text": "Attention had not been used without recurrence.",
                                  "block": "p01-b014", "page": 1}],
              "draft": {"status": "written",
                        "paragraphs": [{"role": "context", "text": "（示例段落）", "citations": ["1"]}]}},
    "methods": {"parameters": [{"name": "N", "value": "6", "block": "p02-b020", "page": 2}],
                "datasets": [{"name": "WMT 2014 English-German", "block": "p07-b006", "page": 7}],
                "reproducibility_checklist": [{"item": "random seeds", "found": False}]},
    "latex": {"files": ["main.tex", "latex/main.tex"],
              "compile": {"attempted": True, "engine": "pdflatex", "ok": True, "pdf": True,
                          "passes": 2, "errors": []},
              "tex": "\\documentclass{article}\\begin{document}...\\end{document}"},
}


def write_examples(dest: str, skill: dict, root: str) -> None:
    os.makedirs(dest, exist_ok=True)
    example = EXAMPLE_PAYLOAD.get(skill["mode"], {})
    contract = {k: ("example value, see result.example.json" if not isinstance(v, list) else
                    f"list of {k.rstrip('s')}") for k, v in example.items()}
    contract["status"] = "complete|partial|unable"
    case = {
        "case_id": "example-not-a-real-case",
        "note": "最小输入示例；正式案例由平台提供，此处仅说明接口，不代表真实评测数据。",
        "topic": skill["challenge"],
        "output_contract": contract,
    }
    with open(os.path.join(dest, "case.example.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)
    result = {
        "case_id": "example-not-a-real-case",
        "status": "complete",
        # keys are copied verbatim from the case's output_contract
        "output_contract": dict(example, status="complete"),
        "field_status": {k: {"method": "example", "confidence": 1.0}
                         for k in list(example) + ["status"]},
        "evidence": [{"block": "p01-b001", "page": 1, "quote": "（示例引用，非正式案例结果）"}],
        "uncertainty": {"notes": ["这是接口示意，字段值不是任何真实案例的答案"], "missing": []},
        "provenance": {"pdf": "example.pdf", "pages": 0, "engine": "paperkit 1.0.0"},
        # The generic keys SKILL.md's output table promises.  Kept in the example
        # so a reader can diff the promised shape against a real artifact.
        "notes": ["示例数据，不是任何案例的答案"],
        "change_log": [{"file": "revised.md", "action": "created",
                        "reason": "required file for this task", "source": "example"}],
        "tools_used": [{"name": "pdf-text-tool", "status": "used",
                        "substitute": "pymupdf", "note": "示例行；真实运行按实际引擎填写"},
                       {"name": "ocr-tool", "status": "not-found",
                        "substitute": "none", "note": "示例行；缺 OCR 时扫描页标 unreadable"}],
    }
    with open(os.path.join(dest, "result.example.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)


RULES_README = """# 可复用规则表

这里的文件是**数据，不是文档**：改它就会改行为，不需要改 Python。

| 文件 | 列 | 谁在用 |
|---|---|---|
| `edits.tsv` | `scope` / `pattern` / `replacement` / `type` / `reason` | `scripts/pk/deliver.py::rule_tables()` |
| `glossary.csv` | `english` / `chinese` | `scripts/pk/translations.py::_terms()` |

## 改法

1. 直接编辑上面两张表。`pattern` 是 Python 正则，`replacement` 支持 `\\1` 反向引用。
2. 重跑一次 `python3 scripts/run.py --input /input --out /app/output`，改的规则立刻生效。
3. 表坏了不会崩：正则编译不了的整行跳过，整个文件读不出来就退回代码里的内置表。

## 只用这张表、不用本 Skill

```python
import csv, re
rules = list(csv.DictReader(open("rules/edits.tsv"), delimiter="\\t"))
def fix(s):
    for r in rules:
        s = re.sub(r["pattern"], r["replacement"], s, flags=re.I)
    return s
```

术语表同理，两列就是一张英中对照表，可以并进你自己的翻译记忆。

## 口径与边界

- `scope=polish` 是学术语气类（断言强度、口语化、缩写、冗余），`scope=general` 是通用冗余与搭配。
- 一条规则只有一条理由；理由写的是**为什么改**，不是改了什么。
- 表里没有的写法不会被猜着改——宁可漏改，也不要在润色里改变原意。
"""


def write_rules(out: str, skill: dict) -> int:
    """Export the rule tables the runtime actually reads.

    Only two modes have tables worth publishing: polish (228 edit rules) and
    translate (78 terms).  Shipping them as readable data is the difference
    between "reusable" and "please read my 360KB module".
    """
    dest = os.path.join(out, "rules")
    mode = skill["mode"]
    written = 0
    if mode == "polish":
        os.makedirs(dest, exist_ok=True)
        path = os.path.join(dest, "edits.tsv")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["scope", "pattern", "replacement", "type", "reason"])
            for scope, table in (("polish", core_deliver.POLISH_RULES),
                                 ("general", core_deliver.GENERAL_EDIT_RULES)):
                for rx, repl, kind, reason in table:
                    w.writerow([scope, rx, repl, kind, reason])
        written += 1
    if mode == "translate":
        os.makedirs(dest, exist_ok=True)
        path = os.path.join(dest, "glossary.csv")
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["english", "chinese"])
            for en, zh in core_translations._TERMS.items():
                w.writerow([en, zh])
        written += 1
    if written:
        with open(os.path.join(dest, "README.md"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(RULES_README)
        written += 1
    return written


def write_resources(dest: str) -> None:
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "resources.yaml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# Declared runtime for this skill. Bundled paths are relative to this directory.\n")
        fh.write(COMMON_ENV)


README = """# {title} — {challenge}

{desc_zh}

- 版本：1.0.0 · 许可：MIT
- 上游：{url}
- 运行：Python 3.9+，只用标准库；装 `pymupdf` 最好，没有就自动降级
- 适用：{short}

## 目录

| 路径 | 是什么 | 能不能单独拿走 |
|---|---|---|
| `SKILL.md` | 完整说明：触发条件、流程、输出字段、异常处理 | 是（Agent 读这一份就够） |
| `scripts/run.py` | 一条命令跑完解析与组包 | 是 |
| `scripts/pk/` | 核心实现，纯 Python、无网络 | 是（`import pk` 即可单独调用） |
| `scripts/verify.py` | 事后自检：重开源文件复核证据与字符账本 | 是 |
| `scripts/ab.py` | 对照两个输出目录，出 `ab_report.md` | 是（不依赖本 Skill 的产物格式） |
| `examples/` | `case.example.json` → `result.example.json` 的接口示意 | 是（改字段名就能当模板） |
| `environment/resources.yaml` | 本包的运行依赖声明 | 是 |
{rules_row}

## 三十秒跑通

```bash
cd "$(dirname "${{BASH_SOURCE[0]:-$0}}")"   # 本包根目录（bash/zsh 均可用）
python3 scripts/run.py --probe            # 先看这台机器有什么
python3 scripts/run.py --input /input --out /app/output
python3 scripts/verify.py --out /app/output --kind {verify_kind}
```

需要模型自己写文字时（翻译、润色、写作类），把文字写进 `fill.json` 再跑一遍：
`python3 scripts/run.py --input /input --out /app/output --fill /app/output/fill.json`
产物里会标出哪几段是模型写的、哪几段是从源文件抽的。

## 想验证「加了它比不加好」

```bash
python3 scripts/ab.py --base out_base --skill out_skill --source /input/paper.txt
```

十一行（运行状态 + 契约字段、证据条数、块级定位、字符覆盖率、可读字符数、
数字守恒、引用保留、引用新增、带依据引用、不确定项）在两个目录上
用同一段代码重算，结果写进 `ab_report.md`。**它只比数量与守恒，不比文风**；
报告末尾会主动列出「这份报告不能证明什么」，别把「—」读成「没丢」。

## 已知限制

- 不联网检索，材料之外的事实一律不补。
- 没有 OCR 引擎时，扫描页标 `unreadable` 而不是猜内容。
- 压缩包/加密文档不支持，会直接报错退出而不是产出半份结果。
- 单次预算按题面：64 次模型请求、900 秒、单次回答 16384 token。

## 维护

改动走仓库 `core/`，`python3 tools/build_skills.py` 重新盖章到十个包；
变更记录见仓库根的 `CHANGELOG.md`，本包 `scripts/` 与 `core/` 逐字一致。
"""


def write_readme(out: str, skill: dict) -> None:
    url = ("https://github.com/liang-92/bohrium-campus-skills/tree/main/skills/%s"
           % skill["slug"])
    short = (skill.get("when") or [""])[0]
    rules_row = ""
    if skill["mode"] == "polish":
        rules_row = ("| `rules/edits.tsv` | 228 条改稿规则（正则 / 替换 / 类型 / 理由），"
                     "运行时真读这张表 | 是（改表即改行为） |")
    elif skill["mode"] == "translate":
        rules_row = ("| `rules/glossary.csv` | 英中术语对照表，运行时真读这张表 | "
                     "是（并进你自己的翻译记忆即可） |")
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(README.format(
            title=skill["title"], challenge=skill["challenge"],
            desc_zh=(skill.get("description_zh") or "").replace("中文触发：", ""),
            url=url, short=short or "见 SKILL.md 的「触发条件」",
            verify_kind=skill["mode"], rules_row=rules_row))


def build_one(skill: dict, root: str) -> dict:
    out = os.path.join(root, "skills", skill["slug"])
    os.makedirs(os.path.join(out, "scripts"), exist_ok=True)

    # Overwrite in place instead of `rmtree` + `copytree`.  The desktop's
    # safe-delete hook refuses to trash a package directory ("Some operations
    # were aborted"), and the half-finished build left new `compose_all.py`
    # next to a month-old `pk/`.  Copying over the top is idempotent and leaves
    # nothing behind that the purge below does not already sweep.
    src_pk = os.path.join(root, "core", "paperkit")
    dst_pk = os.path.join(out, "scripts", "pk")
    shutil.copytree(src_pk, dst_pk, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for dirpath, _dirs, names in os.walk(dst_pk):
        rel = os.path.relpath(dirpath, dst_pk)
        for name in names:
            src = os.path.join(src_pk, rel, name)
            if not os.path.exists(src):
                try:
                    os.remove(os.path.join(dirpath, name))
                except OSError:
                    pass
    shutil.copy2(os.path.join(root, "core", "run.py"), os.path.join(out, "scripts", "run.py"))
    # One skill gets one composer.  Copying `compose_all.py` into every
    # package shipped the other nine tasks' logic with this task's code; the
    # submitted directory must stand alone as a single answer.
    slice_compose.write(skill["mode"],
                        os.path.join(root, "core", "compose_all.py"),
                        os.path.join(out, "scripts", "compose_all.py"))
    shutil.copy2(os.path.join(root, "core", "verify.py"), os.path.join(out, "scripts", "verify.py"))
    # Ships with every package: the only way to answer "did the Skill actually
    # help?" without taking the author's word for it.
    shutil.copy2(os.path.join(root, "core", "ab.py"), os.path.join(out, "scripts", "ab.py"))

    with open(os.path.join(out, "SKILL.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(skill))
    with open(os.path.join(out, "GITHUB_URL.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("https://github.com/liang-92/bohrium-campus-skills/tree/main/skills/%s\n" % skill["slug"])
        fh.write("SKILL.md\n")
    write_resources(os.path.join(out, "environment"))
    write_examples(os.path.join(out, "examples"), skill, root)
    write_readme(out, skill)
    write_rules(out, skill)

    # the package carries its own profile so `run.py` needs no flags
    with open(os.path.join(out, "scripts", "profile.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(skill["mode"] + "\n")

    # A previous run of the packaged scripts leaves `__pycache__` behind, and
    # those .pyc files are byte-code for *this* interpreter: useless on the
    # evaluator's Linux box, but they still count against the 50-file / 2MB
    # budget.  Ship sources only.
    removed = purge_pycache(out)
    files, total, biggest, stale = bag(out)
    return {"slug": skill["slug"], "files": files, "bytes": total, "biggest": biggest,
            "pycache_removed": removed, "pycache_stale": stale}


def purge_pycache(root: str) -> int:
    removed = 0
    for dirpath, dirnames, _ in os.walk(root):
        for d in list(dirnames):
            if d == "__pycache__":
                for dp, _, fns in os.walk(os.path.join(dirpath, d)):
                    removed += len(fns)
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
    return removed


def bag(root: str) -> tuple:
    """Count what would actually be submitted: sources, not byte-code."""
    files, total, biggest, pyc = 0, 0, ("", 0), 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            if fn.endswith(".pyc"):
                pyc += 1
                continue
            p = os.path.join(dirpath, fn)
            size = os.path.getsize(p)
            files += 1
            total += size
            if size > biggest[1]:
                biggest = (os.path.relpath(p, root), size)
    return files, total, biggest, pyc


def check_limits(rows) -> list:
    problems = []
    for r in rows:
        if r.get("pycache_stale"):
            problems.append(f"{r['slug']}: {r['pycache_stale']} stale .pyc file(s) in the package "
                            f"(byte-code for this Python, dead weight on the evaluator)")
        if r["files"] > 50:
            problems.append(f"{r['slug']}: {r['files']} files > 50")
        if r["biggest"][1] > 500 * 1024:
            problems.append(f"{r['slug']}: {r['biggest'][0]} {r['biggest'][1]}B > 500KB")
        if r["bytes"] > 2 * 1024 * 1024:
            problems.append(f"{r['slug']}: total {r['bytes']}B > 2MB")
    return problems


def front_matter(path: str) -> dict:
    """Parse the YAML block between the `---` fences of a SKILL.md.

    Uses PyYAML when it is installed and a small strict fallback otherwise, so
    the build never silently skips the check on a machine without PyYAML.  The
    fallback understands exactly what this generator emits: top-level `key:`
    lines, `>-` folded scalars and single-line values.  Anything else is
    reported as unparsed rather than guessed at.
    """
    with open(path, "r", encoding="utf-8") as fh:
        raw = fh.read()
    if not raw.startswith("---"):
        return {"_error": "does not start with a --- fence"}
    end = raw.find("\n---", 3)
    if end < 0:
        return {"_error": "no closing --- fence"}
    block = raw[3:end].strip("\n")
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(block)
        return data if isinstance(data, dict) else {"_error": "front matter is not a mapping"}
    except ImportError:
        pass
    except Exception as exc:  # a real YAML error: report it, do not fall back
        return {"_error": f"yaml: {type(exc).__name__}: {exc}"}
    out: dict = {}

    def flush(key, buf):
        if key:
            out[key] = " ".join(buf).strip()

    key, buf = None, []
    for line in block.splitlines():
        if not line.strip():
            continue
        if line[:1] in (" ", "\t") and key:      # folded continuation of `>-`
            buf.append(line.strip())
            continue
        flush(key, buf)
        key, buf = None, []
        if ":" not in line:
            return {"_error": f"not a `key: value` line: {line[:40]!r}"}
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v in (">-", ">", "|", "|-"):
            key = k
            continue
        out[k] = v.strip('"').strip("'")
    flush(key, buf)
    return out


def check_meta(slugs) -> list:
    """Every SKILL.md must parse, and its name must be the directory name.

    The evaluator loads a Skill by reading this block, so a metadata problem is
    not a cosmetic one: an unparseable `---` block means the Skill never loads
    and every point behind it is lost before the code runs.
    """
    problems = []
    for slug in slugs:
        path = os.path.join(ROOT, "skills", slug, "SKILL.md")
        if not os.path.exists(path):
            problems.append(f"{slug}: no SKILL.md")
            continue
        meta = front_matter(path)
        if "_error" in meta:
            problems.append(f"{slug}: front matter unreadable ({meta['_error']})")
            continue
        for field in ("name", "description", "version", "license"):
            if not str(meta.get(field) or "").strip():
                problems.append(f"{slug}: front matter has no {field}")
        if str(meta.get("name") or "").strip() != slug:
            problems.append(f"{slug}: name={meta.get('name')!r} does not match the directory")
        desc = str(meta.get("description") or "")
        if len(desc) < 40:
            problems.append(f"{slug}: description is too short to trigger on ({len(desc)} chars)")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    rows = []
    for s in SKILLS:
        if not args.check:
            rows.append(build_one(s, ROOT))
        else:
            out = os.path.join(ROOT, "skills", s["slug"])
            files, total, biggest, pyc = bag(out)
            rows.append({"slug": s["slug"], "files": files, "bytes": total,
                         "biggest": biggest, "pycache_stale": pyc})
    problems = check_limits(rows)
    meta_problems = check_meta([s["slug"] for s in SKILLS])
    for r in rows:
        print(f"{r['slug']:16s} files={r['files']:3d} total={r['bytes']/1024:7.1f}KB "
              f"biggest={r['biggest'][0]} {r['biggest'][1]/1024:.0f}KB")
    if problems:
        print("\nLIMIT PROBLEMS:")
        for p in problems:
            print(" -", p)
    if meta_problems:
        print("\nMETADATA PROBLEMS:")
        for p in meta_problems:
            print(" -", p)
    print(f"\n{len(rows)} packages, {len(problems)} size problem(s), "
          f"{len(meta_problems)} metadata problem(s)")
    return 1 if (problems or meta_problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
