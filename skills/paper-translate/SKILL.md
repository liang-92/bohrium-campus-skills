---
name: paper-translate
description: >-
  Translate research papers segment by segment with a locked glossary, protected numbers/units/citations and a verification pass. Use when a task asks for a Chinese translation of a paper, bilingual paragraph alignment, terminology consistency, or a translation QA report.
  中文触发：文献翻译 / 中英对照 / 术语一致性 / 翻译质检；逐段翻译并锁定术语表，数字、单位、引用编号原样保留，输出翻译核验报告。
version: 1.0.0
license: MIT
---

# Paper Translate — 阅读03 文献翻译

## 用途

Translate research papers segment by segment with a locked glossary, protected numbers/units/citations and a verification pass. Use when a task asks for a Chinese translation of a paper, bilingual paragraph alignment, terminology consistency, or a translation QA report.

本 Skill 交付的不是一段“看起来像结果”的文本，而是一份**可复核的结构化结果**：
每条结论都带页码与块 id（`p07-b012` 形式），读不出的部分如实标注，而不是猜。

## 触发条件

- 任务要求翻译论文/摘要/章节，并要求术语统一、可回看原文
- 需要段落级双语对照、译后核验、译不准处标注
- 长文跨页跨栏，直接整篇翻译会漏段、串段、术语漂移

不适用：与文献无关的任务、纯图片问答、需要联网检索的任务。

### 该触发 / 不该触发

判据是**用户要的东西是不是本 Skill 的产物**，不是句子里有没有出现「论文」「引言」这些词。
下面左列该触发，右列不该触发——误触发比不触发更糟，因为它会悄悄改掉别人没让改的东西。

| 该触发 | 不该触发（交回普通对话） |
|---|---|
| 把摘要/图表标题译成中文或英文，术语按给定表统一 | 「这个英文词是什么意思？」——查词，不是翻译 |
| 已有译文读着像直译，要改得像同行写的，同时锁住数字与单位 | 「帮我润色一段中文」——同一语言的修改走润色 |
| 需要中英对照，且缩写首次出现处要统一 | 「把整本书译完，我只要大意」——超范围，先降级为摘要 |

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
python3 scripts/verify.py --out /app/output --kind translate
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

**术语先锁定，再按批翻译，最后机器核验。**

1. **切段**：按块（而非按页）切分，同页同节内相邻块合并到 ≤700 字符，得到 `s0001…` 段号；
   每段保留 `block`、`page`、`section`、`type`，因此译文永远能回到原文位置。
   参考文献、附录、致谢整节跳过；表格单元格内的文字不切段（表格另由 parse 通道处理），
   避免把“表 3 的 0.1/4.92/25.8”当成正文句子去译。
2. **控量**：总段数封顶 120 段，超出时按“摘要 > 引言/结论 > 方法 > 讨论”的优先级保留、
   其余计入 `deferred_segments` 并在 `notes` 里报数量——宁可明确少译，也不为了凑满而把
   一次 64 请求的预算花在参考文献上。
3. **分批**：`batches` 把段号切成每批 ≤20 段（对应 `rules.batch_size = 20`），
   一次模型请求译一批，避免单次输出被 16384 token 截断而中途丢失后半段。
4. **术语表**：从全文抽高频术语/缩写（`X (ABC)` 形式优先），与内置学术词表合并；
   同一术语只允许一个译名，冲突由 `verify.py` 报错。
5. **保护令牌**：每段提前抽出数字、单位、引用标记 `[12]`、图表编号、公式片段、模型/数据集专名，
   译文中必须原样出现——这一步把“翻译时把 28.4 BLEU 写成 28.4 分”这类错误变成机器可查的问题。
6. **回灌**：Agent 把译文写进 `fill.json` 的 `segments`（`{seg, translation}` 列表），
   重跑 `run.py --fill` 合并；“译了哪些、还剩哪些”由脚本统计，不靠人记。

## 输出

`result.json` / `payload.json` 主要字段：

| 字段 | 内容 |
|---|---|
| `segments[]` | `seg`、`block`、`page`、`section`、`type`、`source`、`protected`、`translation` |
| `batches` | 段号分批，每批 ≤20 段 |
| `deferred_segments` | 因 120 段上限被推迟的段数（0 表示全译） |
| `glossary[]` | 术语、出现次数、建议译名 `zh` |
| `rules` | 术语策略、必须原样保留的令牌、语域、`batch_size`、`how_to_fill` |
| `run.fill` | `--fill` 后回填的段数与仍未译的段数 |

`translation` 初始为空是**设计如此**：这一栏必须由模型逐段填写，脚本不生成译文。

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
python3 scripts/run.py --input /input --out /app/output        # 生成分段、术语表、分批
# Agent 每批 ≤20 段翻译，写 fill.json：{"segments": [{"seg": "s0001", "translation": "..."}]}
python3 scripts/run.py --input /input --out /app/output --fill  # 回灌并统计
python3 scripts/verify.py --out /app/output --kind translate    # 译后核验
```

示意输出（**示例，非正式案例结果**）：

```json
{"segments": [{"seg": "s0001", "block": "p01-b005", "section": "Abstract",
  "source": "The dominant sequence transduction models are based on complex recurrent networks.",
  "protected": {"numbers": [], "citations": []},
  "translation": "主流的序列转换模型基于复杂的循环神经网络。"}],
 "batches": [["s0001", "s0002"]], "deferred_segments": 0,
 "run": {"fill": {"applied": 1, "missing": 0}}}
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
| **术语先行** | 先建术语表再逐句译，同一实体在全文只有一种译法；`terms_used.csv` 可逐条核对 |
| **宁可留空** | 术语表与句式模板都对不上时留空并写「未译」，不做半译半英——半译比留空更难校 |
| **数字单位锁定** | 译前用占位符锁住数字、单位、化学式，译后原样装回 |

哪些**不是**本 Skill 的差异，也一并说清：不联网检索、不替用户判断研究价值、
不在材料缺失时补数据、不做跨文献综述。「没做」比「硬做」更接近可信。

## 异常处理

| 情况 | 处置 |
|---|---|
| 段落超过 700 字符 | 先按块边界切，再退化为定长切；不从句中截断句子语义 |
| 总段数超过 120 | 按章节优先级截断，`deferred_segments` 如实报数，不假装全译 |
| 术语表冲突 | 以首次出现并在标题/摘要中使用的译名为准，其余全部改齐 |
| 公式/符号无法翻译 | 原样保留，前后文用中文衔接，不改写公式 |
| 原文本身残缺（PDF 丢字） | 译文中用 `[原文缺失]` 标注，不猜测 |
| 扫描件/乱码页无正文 | 该页不进分段，`notes` 说明跳过原因，不补写译文 |

## 适用边界

不润色原文、不补写原文没有的内容；诗歌、广告等非学术文体不在适用范围。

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
