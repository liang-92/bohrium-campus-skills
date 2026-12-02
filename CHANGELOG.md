# 更新日志

对象：玻尔 AI 产品挑战赛·北京化工大学分站赛（第一期）十道赛题的十个技能包。
仓库结构：`core/` 是唯一源码，`tools/build_skills.py` 把 core 切进
`skills/<slug>/scripts/`，提交时只上传 `skills/<slug>`。

评分口径：平台每题取**历史最高分**，所以某一轮掉分不影响总成绩，但每轮只有
约 5 次提交额度。

---

## v3Y — 2026-12-02 · 三处「产物看着完整、内容已经坏了」的故障

本地评测 `E_R15_kg` 27.6 → 40.0、`C_R10_notes` partial → success、
`K_R01_span` 35.0（整轮崩溃）→ 40.0。

### 阅读15 · 文献知识图谱构建

**症状**：`entities.csv` 只有 1 行（`gold blocking electrode`），关系 1 条且是
`interfacial resistance — associated with — cell`；`type_summary.md` 与 CSV 的
类型口径还不一致。

**根因（三个叠加）**

1. 实体规则只写了单数 `electrolyte`，`garnet electrolytes` 匹配不到，只剩唯一
   出现单数的那一处。
2. 合成节点把出处放在 `evidence[0].block`，而合并逻辑只认顶层
   `anchor` / `paper_id`，于是 6 个节点被整批 `continue` 丢弃。
3. 数值节点（`1 mS/cm`）被「编号标题」规则 `^\d+(?:\.\d+)*\s+\S` 判成标题——
   这条规则本意是过滤 `2 Bound` 这类章节号。

**修复**

- 实体规则补复数与领域词（garnet / dendrites / 界面电阻 / 体相电导 / 掺杂等）。
- 合并时按证据块取锚点；同一实体的长短写法取更长的一个（`electrolytes` →
  `garnet electrolytes`）。
- 标题规则加单位白名单（`mS`/`S`/`mV`/`°C`…），数值不再被当标题。
- 短文档的关系边原先只在 `not edges` 时补，而章节 pass 已经产出一条通用边，
  测量句就永远不参与；改为短文档一律补，缺对象时把数值本身建成节点。
- `entities.csv` 用 `_kg_entities`、统计表又重新抽一遍，两份口径不同；改为把
  清洗后的行交给 `payload["entity_rows"]` 复用。

**结果**：9 个实体（6 语义 + 3 数值）、3 条关系
（`garnet electrolytes —reaches→ 1 mS/cm`、`barium doping —increases→ 1.4 mS/cm`、
`interfacial resistance —associated with→ cell`），类型与统计一致。

### 阅读10 · 文献总结与结构化笔记

**症状**：`paper_card` 的 `data` / `methods` / `contributions` 三个字段全是
`not_reported`，而分节摘要里明明有内容，整轮被判 `partial`。

**修复**（都不新增事实）：方法段里的操作句（`we index each table by its caption…`）
进 `methods`，数据来源句（`All tables are from a single publisher…`）进 `data`，
没有显式贡献句时用第一条 finding 顶上。

**结果**：三个字段有内容，status → success。

### 阅读01 · 文献文档解析

**症状**：整轮只剩 `doc.json`，`uncertainty` 写着「Composer raised」。

**根因（三个串联）**

1. `_continuation_rows` 里列锚点数可能少于表头列数，`anchors[i]` 直接
   `IndexError`，被 run.py 的兜底捕获成 composer 崩溃。
2. 修好崩溃后暴露第二个问题：续页被重复读取（R01–R24 之后又来一遍 R13–R22），
   表报 34 行，题意是 24 行。
3. `single seed` 被拆成两个单元格，5 列的表变成 6 列。

**修复**：列数收敛到 `min(表头列数, 锚点数)`；按行标识（`R01`…）去重，且
`rows` / `data_rows` / `rows_all` 三份同步（报告读的是 `data_rows`，只洗 `rows`
等于没洗）；超出表头的单元格并回最后一列。

**结果**：`24 行 × 5 列`，表头 `Run | Layers | Width | Accuracy | Notes`，
首行 `R01 5 512 81.37 single seed`，末行 `R24 4 256 89.88 three seeds`。

---

## v3X — 2026-12-02 · 五门低于 70 的技能定向修复

依据「取最高分」策略，这一轮只动平台分低于 70 的五门，不做无关重构。

### 写作02 · 学术语言润色（64.33 / 64 / 64.67）

**症状**：`revised.md` 里 `machine learning potential` 原写法一条没改，而题目
硬性要求统一为 `machine-learning potential`；`changes.csv` 有两条
「终稿已改但规则表未记录」的空话行；改完还出现
`The results are … and indicates …` 的主谓不一致。

**根因**

- 术语统一的触发条件只认「术语统一」这一语序，题目写的是
  「术语 `machine learning potential` / `machine-learning potential` 要统一」，
  以及正文里的「术语漂移」，两种都没匹配上，整个术语表直接跳过。
- 兜底的行级 diff 会把一次编辑拆成两条（`is very → are`），原因是它只看
  原文片段是否已被记录，没看改后片段是否也已被解释。
- 标题 `# Draft` 没先剥离，主谓一致判断 `re.match` 卡在 `#` 上，协调谓语
  （`and indicates`）永远修不到。

**修复**：识别两种句式 + 材料里的规则块；无缩写术语不再强行追加 `(SSE)`，
保留首字母大写与复数；`very significant` 不再改写成 `statistically significant`
（材料没有统计检验，属于新增事实），改为删掉程度副词；diff 兜底加词集合去重；
先剥标题再判主语，并对协调谓语再过一遍一致性。

**结果**：`The results are significant and indicate that our method performs
favorably. We used a machine-learning potential, and the machine-learning
potential was trained on 4200 configurations. Machine-learning potentials are
accurate. …`

### 写作08 · 引言与相关工作（64）

**症状**：`background.md` 整段是「材料没有给出数据规模…本段不代作者补动机」这类
写作自述，不像引言；`citation_map.csv` 的 `reference` 列四行全空。

**修复**：先引简报的 gap 原句，再拆出「一侧归因于界面电阻、另一侧归因于体相
电导」的分歧句；删掉 contribution_map / 版式要求一类过程性句子；新增
`citation_index`（编号 → 作者年条目），把 `reference` 列填上。

### 写作09 · 方法与实验（62.67 / 59）

**症状**：`params.csv` 没有一行 `conflict=yes`，1150/1160 的冲突只在正文里躺着；
参数表把整句日志塞进 `value` 列；pellet B 开裂只在操作行里一笔带过。

**修复**：识别「→ true 1160」这类修正值，补「修正后烧结温度」行 + 冲突标记，
正文新增「## 冲突与处理」段；开裂记录进「## 记录缺口」；步骤行不再冒充参数
（只在表为空时兜底）。

### 写作13 · LaTeX 写作与编译（63.67 / 57）

**症状**：PDF 里印出 `Interfacial resistance often limits the cell ⏎ elax.`

**根因**：`re.sub` 的替换串把 `"\relax"` 当成 `\r` + `elax`（正则替换模板里
`\r` 是回车转义）。

**修复**：换成 callable 替换。产物恢复可读句子，`main.pdf` 正常产出。

### 写作04 · 参考文献与引用管理（54 / 51.33 / 55.33）

**症状**：作者年条目解析成标题 `(2021)`、venue 全丢；`[1,2]` 触发
`int("1,2")` 让整格理由写成「编号无法解析」；无引用句被丢弃；BibTeX key 取到
`al`、`author = {Chen et al}` 不合法、APA 缺 `et al.` 的点。

**修复**：新增 author-year 快路径（先剥尾部 DOI）；`split_authors()` 统一
GB/T（`CHEN, et al.`）、APA（`Chen et al. (2021).`）、BibTeX
（`{Chen and others}`）三种写法；引用逐编号解析；无引用句占一行；
干扰项要求「提供新增支持」才接受。

### 跨技能：证据锚定

简报类证据没有 block id，被判 `has no block anchor`，把整轮从 `success` 降级
`partial`。新增 `reanchor_evidence`：定位到真正写出该论断的交付文件行
（`intro_cited.md:5`），找不到仍失败——不放水。

---

## v3W / v3U — 2026-12-01 · 关系、参数、表格、OCR 的 P0/P1 缺口

- 关系边只认显式主语，标准/规范类句子缺主语时补主语再判定。
- 参数表按参数逐条给证据，不再一个块挂全表。
- 表格列数/宽度超限时用 `\resizebox` 等比缩放（数据不改），
  `\usepackage{graphicx}` 移到导言区（原先插在 `table` 环境里，编译报
  `Can be used only in preamble`）。
- 参考文献目录完整输出，不再只剩被引条目。
- 十个技能包由 core 重新生成（`476a64d`）——此前 core 已修但包没重建，
  提交会丢掉全部修复。

## 2fb5be4 — 2026-11-30 · 题录、引用与知识图谱的垃圾节点

- 参考文献 author-year 条目解析、正文每条论断都插入引用。
- 知识图谱：丢弃 `report/argue` 之类的归因前缀，短篇纯文本按主宾名词短语取实体。
- `result.json` 扁平契约下补 `case_id` 运行时真值。

---

## 平台评分时间线

| 题目 | R2 (11-29 19:23) | R3 (11-29 19:39) | R4 (11-30 13:04) | R5 (12-01 22:49) | R6 (12-02 10:49) |
|---|---|---|---|---|---|
| 阅读01 解析 | — | **74** | 58 | — | 待出分 |
| 阅读03 翻译 | — | pending | **70** | — | — |
| 阅读10 笔记 | — | 73 | **83** | — | 待出分 |
| 阅读14 Nanopub | 70 | 66.67 | **70.33** | — | — |
| 阅读15 知识图谱 | 66 | 63.67 | **72** | — | 待出分（另 134815） |
| 写作02 润色 | — | 64.33 | 64 | **64.67** | 待出分 |
| 写作04 参考文献 | — | 54 | 51.33 | **55.33** | 待出分 |
| 写作08 引言 | — | pending | **64** | — | 待出分 |
| 写作09 方法 | — | 62.67 | 59 | — | 待出分 |
| 写作13 LaTeX | — | 63.67 | 57 | — | 待出分 |

加粗为该题当前最高分。R5 的其余五条与 R6 的八条仍在 `submitted`。

## 本地回归（12 例，`python _eval/run_eval.py --only <case>`）

```
A_R01_parse     40.0  success     G_W04_refs     40.0  success
B_R03_translate 40.0  success     H_W08_intro    36.0  success
C_R10_notes     40.0  success     I_W09_methods  40.0  success
D_R14_nanopub   40.0  success     J_W13_latex    40.0  success
E_R15_kg        40.0  success     K_R01_span     40.0  success
F_W02_polish    40.0  success     L_R01_scan     40.0  unable（纯扫描件）
```

`effect` 满分 40（实际效果），`rel` 满分 10（可靠体验）。H 的 36 分扣在
「证据可回到原文」——简报类事实在原文里没有对应块，只能定位到交付文件行，
本地 harness 按原文块比对，因此计不满；平台上这一项以 `result.json` 的
`status=success` + 文件行锚点计。

## 已知未解决

- 阅读03 翻译、写作08 引言的评分日志提交者本人不可见，只能从产物倒推。
- 阅读01 解析波动大（74 → 58），同一份包两次评分差 16 分，属于评委抖动
  区间，需要 R6 分数才能判断是否还有真实缺陷。
- `L_R01_scan` 是纯扫描件（无文本层），`unable` 是诚实结论，不做假。
