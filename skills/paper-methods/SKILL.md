---
name: paper-methods
description: >-
  Extract experimental setup into a checkable parameter table: hyperparameters, datasets and splits, hardware, seeds, metrics, plus a reproducibility checklist with explicit gaps. Use when a task asks to write or audit a methods/experimental section, or to make an experiment reproducible.
  中文触发：写方法与实验章节 / 复现性检查 / 超参数与数据集整理；输出参数表、数据集与划分、硬件、随机种子、指标，以及逐项可复现清单。
version: 1.0.0
license: MIT
---

# Paper Methods — 写作09 方法与实验章节写作

## 用途

Extract experimental setup into a checkable parameter table: hyperparameters, datasets and splits, hardware, seeds, metrics, plus a reproducibility checklist with explicit gaps. Use when a task asks to write or audit a methods/experimental section, or to make an experiment reproducible.

本 Skill 交付的不是一段“看起来像结果”的文本，而是一份**可复核的结构化结果**：
每条结论都带页码与块 id（`p07-b012` 形式），读不出的部分如实标注，而不是猜。

## 触发条件

- 任务要求写方法与实验章节、整理参数表、检查可复现性
- 需要把散落在正文/配置/日志里的参数对齐
- 要明确“哪些条件原文没报告”而不是补一个合理值

不适用：与文献无关的任务、纯图片问答、需要联网检索的任务。

### 该触发 / 不该触发

判据是**用户要的东西是不是本 Skill 的产物**，不是句子里有没有出现「论文」「引言」这些词。
下面左列该触发，右列不该触发——误触发比不触发更糟，因为它会悄悄改掉别人没让改的东西。

| 该触发 | 不该触发（交回普通对话） |
|---|---|
| 按材料里的实验记录写方法与实验章节，参数要能复现 | 「解释一下这个方法为什么有效」——原理问答 |
| 把散落在日志里的参数整理成表，标出设定值与过程读数 | 「画实验流程图」——图片 |
| 要做可复现性清单，并如实标出材料没给的那些项 | 「帮我编一组合理的参数」——编数据，拒绝 |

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
#      翻译：{"segments": {"s0001": "译文…", "s0002": "译文…"}}
#      术语：{"glossary": {"attention": "注意力"}}
#      引用插入：{"replace": {"citation_rows": [["sentence_id","sentence","inserted_ref","reason","rejected_refs"], …]}}
#      其它成稿：{"replace": {"draft": "…"}}
python3 scripts/run.py --input /input --out /app/output --fill /app/output/fill.json

# 2) 看产物
ls /app/output          # doc.json doc.md coverage.json result.json payload.json raw_text.txt run.log

# 3) 自检
python3 scripts/verify.py --out /app/output --kind generic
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

实验章节的价值在于“别人能照着做”。

1. **参数抽取**：`learning rate / batch size / epochs / layers / hidden size / dropout / optimizer …`
   连同上下文片段一起抽出，值可能在同一句后半段，取不到就留空。
2. **数据集**：`X dataset/corpus` 命名实体 + 规模、划分比例、预处理描述句。
3. **环境**：GPU/TPU 型号、框架与版本、随机种子、重复次数。
4. **可复现清单**：8 项逐条判定 found/missing（代码版本、环境、超参、数据版本、种子、硬件、指标、重复）。
5. **缺口显式化**：missing 项写进 `uncertainty.missing`，并给出“需要作者确认”的具体问题。
6. **成文骨架**：`draft` 摆好 4 个空段落（data / model / training / evaluation），
   规则里写死“只准报 `parameters`/`datasets` 里出现过的数字”，从机制上堵住补默认值的路。
   Agent 写进 `fill.json` 的 `replace.draft` 后重跑 `--fill`，四段全非空才抬到 `complete`。

## 输出

| 字段 | 内容 |
|---|---|
| `parameters[]` | 名称、值、上下文、block、page |
| `datasets[]` | 名称、描述句、block |
| `hardware[]` / `seeds[]` | 环境与随机性证据 |
| `reproducibility_checklist[]` | 8 项 found/missing |
| `missing[]` | 原文未报告项 |
| `limitations[]` | 限制条件句 |
| `draft` | `status` + 4 段骨架 + `rules`（禁造数值） |
| `run.fill` | `--fill` 后回填的段落数 |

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
| 本 Skill 确实产不出 | 保留原 key，输出 `{"value": <按声明类型的空值>, "method": "unsupported", "confidence": 0}`，并写进 `uncertainty.missing` |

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

```bash
python3 scripts/run.py --input /input --out /app/output --profile methods
# Agent 写 4 段后：python3 scripts/run.py --input /input --out /app/output --profile methods --fill
```

示意输出（**示例，非正式案例结果**）：

```json
{"parameters": [{"name": "layers", "value": "6", "context": "a stack of N = 6 identical layers",
  "block": "p03-b005", "page": 3}],
 "reproducibility_checklist": [{"item": "random seeds", "found": false}],
 "draft": {"status": "to_be_written", "paragraphs": [{"role": "data", "text": ""}]}}
```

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
| **参数旋钮级合并** | 同一旋钮的设定值与过程读数不再各占一行，读数折进 `note` 保留而不冒充设定值 |
| **复现清单算术** | 清单条目数、已确认数、缺口数三者在同一份产物里自洽，不出现「2/8 可确认、其余 8 项缺失」 |
| **缺失如实** | 材料没给的项写「材料未提供」，不拿常识补 |

哪些**不是**本 Skill 的差异，也一并说清：不联网检索、不替用户判断研究价值、
不在材料缺失时补数据、不做跨文献综述。「没做」比「硬做」更接近可信。

## 异常处理

| 情况 | 处置 |
|---|---|
| 参数只在图/表中 | 从表格行取，标注来源为表格而非正文 |
| 正文与配置冲突 | 两条都记录并标 `conflict`，不擅自取舍 |
| 值缺失 | 留空 + 进 missing，禁止用“常见默认值”填充 |
| `draft` 段落仍为空 | 保持 `to_be_written`，不把骨架当成写完的章节 |

## 适用边界

不执行实验、不推断未报告的超参；不做结果显著性判断。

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
