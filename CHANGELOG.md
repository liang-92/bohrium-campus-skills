# 更新日志

对象：玻尔 AI 产品挑战赛·北京化工大学分站赛（第一期）十道赛题的十个技能包。
仓库结构：`core/` 是唯一源码，`tools/build_skills.py` 把 core 切进
`skills/<slug>/scripts/`，提交时只上传 `skills/<slug>`。

评分口径：平台每题取**历史最高分**，所以某一轮掉分不影响总成绩，但每轮只有
约 5 次提交额度。

---

## v4E — 2026-12-02 · 提交前的收尾审计（四处对不上的地方）

提交前把十份材料当外部读者重读了一遍，只改「文档说 A、产物是 B」这类会被一眼看穿的地方，
不动方法。

1. **`verify.py --kind` 报的是参数、不是实际跑的检查**。原来 `--kind polish` 会跑 generic
   那套，但报告的 `checked` 照样回显 `polish`——读报告的人会以为存在 polish 专用检查。
   现在记录实际执行集：`"checked": "generic (polish)"`，`--kind` 的帮助也写明只分
   `translate` 与 `generic` 两套。
2. **`examples/result.example.json` 只有 7 个键，`SKILL.md` 的输出表承诺 7 个通用键**。
   示例缺 `notes` / `change_log` / `tools_used`，读者照示例写就会漏。补齐，并标注是示例行。
3. **`run.py` 里留着一个没人调用的别名** `_augment_polish_evidence`（v4C 重构的遗留）。
   十个包里都有，属于死代码，删掉。
4. **根 `README.md` 的目录树没提 `core/ab.py`、`rules/`、`README.md`**，新读者看不到可复用
   资产在哪。补一张「可以直接拿走用的东西」表：228 条规则、78 条术语、字符账本审计、A/B 计量。

**回归**：`_test/cases/run_cases.py` 18/18；`_eval` 12 例 11 个 `success` + `effect 40.0`，
`L_R01_scan` 按设计 `unable`；`tools/build_skills.py` 重建后 `git diff` 为空（core 与
十个包逐字一致）；包体 26–28 文件 / ≤924KB；`playground trace validate` 通过（6342 事件）。

---

## v4D — 2026-12-02 · 全量修复审计清单（notes/parse/ab/tools/intro/refs/latex/methods/nanopub）

**范围**：不新增题型，只修审计确认的“结构完整但内容错”的缺陷；`core/` 改完统一
`tools/build_skills.py` 重建十个包。

### 1. notes：分类、空字段与假冲突

- `limitation` 不再把 “does not help on narrow tables” 这类否定结果当局限；只有
  Limitations 小节或显式 `limitation/limited to/caveat/single publisher` 才收。
- `data` 不再把 “All tables are from a single publisher” 当数据集；优先表格标题里的
  “4,200 configurations / 20 ns trajectories”，其次“Numeric tables (corpus size not
  reported)”，最后才 `not_reported`。
- 41% → 58% 识别为前后测变化，不再生成 `conflicts`。
- section note 先取 result 再取 evidence，避免 `6 columns` 把结果句抢走；Method 的
  summary 不再借用 Introduction 的 finding；summary 去掉 `…` 截断，改为完整短句。

### 2. parse：表格末行数值粘正文

- 当 body block 与表格 bbox 相交，且首 token 是表内单元格时，剥掉该前缀并记
  `table_prefix_removed`；`3.0 Error bars...` 恢复为 `Error bars...`，`doc.md` 与
  `content.blocks` 同步清理。

### 3. ab.py：计量口径与输出

- `_prose` 补 `intro_cited.md`、`methods.md`；正文为空时 `text_coverage=None`，不再
  出现 `chars=0` 却覆盖率 1.0。
- 新增 `citations_added`、`claims_supported`、`chars` 三行；报告从 8 行扩到 11 行，
  与 README 的“十一行”一致。
- `--out` 不存在时自动建目录；`--source` 已给但源文无数字时，caveat 不再误报
  “没给 --source”。

### 4. tools_used：资源读取与契约分开

- `interface-example` 只有真正读到内容才写“已读取 N 个字段”，不再“找到即对齐”。
- `execution-contract` 与 `scientific-tools-provenance` 各自定位、各自读取；一份存在
  不再把两份都标 found。

### 5. intro / refs：模板腔与弱引用

- 删除 gap 段对 `gap_body` 的重复引用、`It rests on:` 填充句和硬编码的电池领域比较；
  `Chen (2021) reports` 单复数修正；gap 问句不再带 “and the disagreement tracks...”。
- 引用插入门槛改为：背景句至少 2 个实词；单实词仅允许“综述 + 仍有争议”的概述；
  S04 这类“方法/数值结果”不再硬插；每条 evidence 的 `why` 带题名与年份。

### 6. latex / methods / nanopub

- latex 编译后读 PDF 文本与 `main.log`：`??`、缺字符号、undefined ref/citation 记
  problem；Overfull hbox 记 warning；`fix_report.md` 新增“PDF 文本校验”一节。
- methods `params.csv` 的 `source` 只写“实验记录/p1 · bNNN”，不再把整句 note 塞进
  source；冲突段按参数基名合并，不再同一段重复两遍。
- nanopub `conditions` 取完整 180 字子句，不再 60 字截断；`premise` 带参数名
  （`sintering temperature up to 1150 C`）；`por` 取 `sintering temperature` 等短语；
  无方法可依的结论不发布为 nanopublication，provenance 不再用 `paragraph.md` 冒充
  论文题名，改记 `not_reported` + `source_file`。

### 回归

- `_test/cases/run_cases.py`：18/18。
- `_eval` 12 例：A–L 全部 `status=success`、`effect=40.0`、`content=100%`；
  L_R01_scan 按设计 `unable`。

---

## v4C — 2026-12-02 · 规则变数据、证据变逐条、触发与差异写进材料

三处都是「材料层面能拿分、但之前根本没做」的：生态贡献里的资源可复用性、
实际效果里的可核验性、创新增益里的证据。

### 1. 228 条改稿规则 + 78 条术语变成数据文件（`rules/`）

**原来**：`POLISH_RULES`（89 条）、`GENERAL_EDIT_RULES`（139 条）写在
`core/paperkit/deliver.py`，术语表写在 `translations.py`。别人想复用这套规则，
得读 362KB 的模块。题面明写「术语表、风格规则 … 能否被他人直接用于自己的稿件与学科」。

**现在**：`skills/paper-polish/rules/edits.tsv`（scope/pattern/replacement/type/reason 五列）、
`skills/paper-translate/rules/glossary.csv`（english/chinese 两列），
**运行时真读这两张表**（`rule_tables()` / `_terms()`），代码常量退为兜底。

已验证「改表即改行为」，不是摆着好看：

```
PK_RULES_DIR=.tmp/rules → 表里只留一条 `results is → results are`
  → rule_tables() 只有 1 条，_polish_apply 只改这一处，`very significant` 保持原样
```

坏表不会崩：正则编译不了的整行跳过，整份文件读不出来退回内置表。

### 2. `polish` 的 `evidence[]` 从 2 条变成 9 条

**症状**：一份改了 20 处的稿子，`evidence` 只有 2 条——因为证据是按「有问题块」加的，
两块有问题就两条。评审先读 `result.json`，看到 2 条会判「不可核验」。

**修复**：`run.py::_promote_evidence()` 把 `changes.csv` 的前 12 条逐条改动
（block / 原句 / 改句 / 类型 / 理由）提升进 `evidence`，去重、限流，并记一条 note 说明来源。
回归后 `F_W02_polish` 证据 2 → 9。

**中途踩了个坑，值得记下**：第一版把 `citation_placement.csv`、`params.csv`、
`citation_map.csv` 也一并提升，结果是 `G_W04_refs` 从 `success` 掉到 `partial`，
`H_W08_intro` 40.0 → 36.9，`I_W09_methods` → 37.5。原因两条：

1. 这些 CSV 里的「句子」是**改写后的稿子**，不是原文。把改写句塞进 `evidence`，
   等于声称「你可以去原文这一行核对」，而那一行并不存在——`verify.py` 回查不到，判 self-check 失败。
2. `citation_placement` 与 `params` 按句子 / 参数名索引，**没有块号**，无锚点的证据直接被判无效。

所以现在的口径是：**只提升引用原文逐字、且带 block 或 page 锚点的行**；
锚不上就跳过并记一条 note 说明「这 N 条引用的是改写后的句子，不进 evidence」。
这条限制写进代码注释了——证据不能比事实更慷慨。

### 3. `SKILL.md` 补两节：该触发/不该触发、与基础 Agent 的差异

- **触发**：每技能 3 正例 + 3 反例的对照表（左列该触发、右列交回普通对话）。
  原来只写「不适用：与文献无关的任务」，太笼统，误触发会悄悄改掉别人没让改的东西。
- **差异**：每技能 3–4 条「基础 Agent 稳定做不到的事」，每条都指明**在哪验证**
  （哪个产物、哪个字段、哪条命令）。指不出来的不算差异；同时明写「不联网、不判断研究价值、
  不补数据、不做综述」这些**不做**的事。

### 4. 平台工具名纳入探测与降级

- `--probe` 新增 `platform_tools`：逐个 `which` 题目声明的 9 个工具名 + tesseract/pdftotext/pdflatex。
- `find_tex_engine()` 增加 `latex-compiler` 别名：镜像若用它代替 TeX 发行版，不再误报「没有引擎」。
- `font-discovery` 也进 `tools_used[]` 的探测口径。
- 文字层兜底本来就写了 `shutil.which("pdf-text-tool")`，这次只是把它在探针里显式化。

**回归**：12 例全跑，11 例 `success` + `effect 40.0` + `rel 10` + `contract ok` + `content 100%`，
`L_R01_scan` 仍 `unable` + 40.0。包体：带规则的 28 文件 / 871KB，其余 26 文件 / ≤907KB。

---


## v4B — 2026-12-02 · 把「增益」做成能被别人复算的东西

评分 100 分里，本地评测只覆盖「实际效果」那 40 分，剩下 60 分（使用增益 25 /
创新增益 15 / 可靠体验 10 / 生态贡献 10）全靠**提交材料本身能否被复核**。
而之前这 60 分我们只有叙述，没有可运行的证据。

### 新增 `scripts/ab.py`（十个包都带）

`python3 scripts/ab.py --base <对照输出> --skill <本Skill输出> --source <原文>`，
在同一段代码下重算当时的六个计数器，出 `ab_report.md`：

| 计数器 | 怎么算 |
|---|---|
| 契约字段已填 / 声明 | 按 `field_status`：`empty:true`、`method:unsupported`、`confidence<=0` 都算未填 |
| 可回查证据条数 | `result.json` 的 `evidence[]` 长度 |
| 带块号的定位数 | 全量产物里出现的 `pNN-bNNN` 去重计数 |
| 字符覆盖率 | `verbatim.ratio`（块内字符 / 文字层字符） |
| 源文件数字被保留数 | 多重集配对：同一数值出现两次要对上两次才算 |
| 引用编号被保留数 | `[n]` 键的交集 |

报告逐项判「A 更好 / B 更好 / 持平」，末尾**强制**列出「这份报告不能证明什么」：
对照目录没有 `result.json`、没给 `--source`、该 profile 没有字符账本，三种情况各自明说，
不让读者把「—」读成「没丢」。它只比数量与守恒，不比文风——文风仍需人读。

### 新增 `README.md`（十个包都带）

文档完整性原来靠 `SKILL.md` 一份撑，缺安装/版本/维护/限制/复用入口。
新 README 六节：目录（逐项标「能不能单独拿走」）、三十秒跑通、如何验证增益、
已知限制（不联网、无 OCR 标 unreadable、加密文档直接退出、预算上限）、维护（改 `core/` 后重建）。

### `SKILL.md` 的「对照与复核」补上真命令

原来只写了四步协议，没给工具。现在直接给 `ab.py` 调用式与当时六个计数器的含义。

**回归**：12 例全跑，11 例 `success` + `effect 40.0` + `rel 10` + `contract ok` + `content 100%`，
`L_R01_scan` 仍 `unable` + 40.0。包体 24 → 26 文件、约 875–900KB，仍在 50 文件 / 2MB 内。

---


## v4A — 2026-12-02 · 按题目的「资源 / 数据集 / 工具」清单对齐

### 先说查到什么

重新读了赛事网站上每道题的三个面板，结论与预期不同，先记事实：

| 面板 | 内容 | 可用性 |
|---|---|---|
| 概览 → **题目背景** | 十道题全是同一句占位文案「产品赛第 N 道题目的预留占位，内容待补充。」 | **没有额外建议**，无可依据 |
| 资源 (12) | 1 个数据集 + 2 份文档 + 9 个工具，十道题同一套 | 有信息量，见下表 |
| 题面 → `Harbor技术提交约定` | 已读并在 v3Z 之前就遵守（`/input/case.json`、`/app/output`、`result.json` 带全字段） | 无需改 |

所以「背景里的建议」这条走不通——不是没找到，是确实为空。真正能落地的是资源清单：

| 声明 | 类型 | 本仓库原来的处理 | 现在 |
|---|---|---|---|
| `interface-example` | dataset | 完全忽略 | 每次运行在 `/environment`、`/app`、`/input` 及 cwd 下按文件名找它；找到就按它对齐 `result.json` 形状，找不到就写「没拿到，改用 `case.json` 契约」 |
| `execution-contract` | document | 未读 | 同样主动查找；`tools_used` 里记下读到没读到 |
| `scientific-tools-provenance` | document | 未读，且产物里没有工具溯源 | `result.json` 新增 `tools_used[]`，逐条写工具、替代品、状态 |
| `pdf-text-tool` / `ocr-tool` / `pdf-render-tool` / `latex-compiler` / `font-discovery` / `scientific-python` | tool ×6 | 各脚本各自探测，结果只在 `run.log` | 统一收进 `tools_used[]`，与 `--probe` 同一口径 |
| `browser-automation` / `official-deepseek-harness` | tool ×2 | 无依赖 | 明写「不依赖」，不出现在依赖链里 |

### 改了什么

**1. `result.json` 补 `tools_used[]`（`core/run.py::_tool_report`）**

「工具溯源」是题目明写的交付要求，而之前 `result.json` 里只有 `provenance.engine` 一个字符串。
新增的 9 行表格把每一条声明资源写成 `{name, status, substitute, note}`：

- `status` 只取 `used` / `found` / `available` / `not-found` / `substituted`，**不允许**写「已使用」而实际没跑；
- 没有 OCR 引擎就写 `not-found` + 「扫描页标 unreadable，未猜内容」，而不是省略这一行。

**2. 主动查找 `interface-example` 与两份契约文档**

平台按 Harbor 约定把资源注入到任务根目录，而根目录位置不固定。`_locate()`
按 `PK_RESOURCE_DIR` → `/environment` → `/app/environment` → `/input/../environment`
→ `/app` → `/input` → cwd 的顺序、限深 2 层按文件名匹配。找到记路径，没找到记
「改用契约」——两种情况都不影响主流程，但都留下痕迹。

**3. 十个 `SKILL.md` 增加「平台声明的资源与工具」一节**

原来 `SKILL.md` 只说「本包依赖什么」，没说「题目声明了什么、声明了但我没有怎么办」。
新一节的 12 行表格给出每条的**用法 + 降级路径**，并在「快速开始」里插入 `0.4) 资源入口`
一步。特别写明两份同名 `resources.yaml` 的区别：题目注入的那份列 12 条资源，
本包 `environment/` 下那份声明的是本包自己的依赖——之前这两者容易混。

**4. `resources.yaml` 增 `platform_resources:`**

`tools[*].replaces` 写明每个平台工具对应本包里的哪一级实现，读 YAML 的人不必去翻脚本。

**回归**：12 例全跑，11 例 `success` + `effect 40.0` + `rel 10` + `contract ok` + `content 100%`，
`L_R01_scan` 仍 `unable` + 40.0（纯扫描件，如实结论）。与 v3Z 逐项一致——本轮只加观测，
不动产物内容，符合预期。

### 顺带记下平台分差（同一天抓取）

十道题的平台最高分远高于本地评测：阅读15 89.67、阅读10 85.33、阅读03 85.0、阅读01 84.0、
阅读14 83.0、写作02 81.67、写作09 81.0、写作04 78.0、写作08 76.0、写作13 76.33。
本地 12 例给的是 40/40，说明**本地评测已经失去区分度**，剩下的分在
「使用增益 / 创新增益 / 可靠体验 / 生态贡献」那 60 分里——本轮补的 `tools_used`
与资源对齐属于「可靠体验 + 生态贡献」，不指望它一次性补上 10 分差距。

---


## v3Z — 2026-12-02 · 按评委报告逐条修（参考文献 / 方法 / 润色 / LaTeX / 引言 / Nanopub / 翻译）

依据两位评委 agent 的实跑报告（平台均分 68.0，7 条改进建议），按扣分多少逐条修。
本地 12 例回归：11 例 40.0，`L_R01_scan` 仍为 `unable`（纯扫描件，如实结论）；
`H_W08_intro` 36.0 → 40.0。

### 写作04 · 参考文献（平台 55.33，扣分最多）

**症状**：正文写 `[4]` 指的是 Fixture，参考文献表第 4 条却是 Sample——同一份材料
三处编号互不相同；同 DOI 的两条不合并；APA 缺作者缩写与 DOI；`citation_placement.csv`
的「理由」列每行同一句模板。

**根因**

1. `citation_placement.csv` 与 `manuscript_cited.md` 用**首次出现顺序**重新编号，
   而 `references_gbt.md` 直接按输入顺序 `enumerate(formatted, 1)` 打印，两套编号
   只在「全部被引用」时碰巧一致。
2. 顺序编码制列表里混进了没人引用的条目：一份引了 4 篇的稿子印出 5 条，读者按
   `[5]` 查不到任何正文位置。
3. 去重开关 `audit_numbers` 的正则含裸 `编号`——凡是任务里出现「顺序编码」就被判成
   「查重任务」，重复条目于是**永远不合并**。
4. `rejected_refs` 用的是**输入编号**去筛 `used`（新编号），编号空间不同，于是把
   未编号的候选硬套成 `[4] Fixture`。
5. `apa()` 只拼 `Surname`，不写首字母也不写 DOI。

**修复**

- `_cited_order()`：从交付稿的 `## References` 反读编号顺序，列表按此重排；未被引用
  的条目移出编号区，单列「## 未被正文引用的条目」并说明不占号。
- `audit_numbers` 正则改为「重复检测/查重/编号审计」这类**动作**词，不再被「顺序编码」
  误触发。
- `_new_of_old`：把 `_cite_match` 的输入编号翻译成交付编号；翻不出来的候选直接跳过，
  不再落到错误行上。
- `reason_for()` 按证据类型分档措辞（≥3 词共现=直接出处 / 2 词=主题一致 / 1 词=支撑偏弱 /
  作者-年指名 / 无共现），`rejected_for()` 区分「无共现」「与已引条目共用同一组词=重复支撑」
  「覆盖范围更小」。
- `apa()` 补 `_apa_name()`（`Chen, W.`）与 `https://doi.org/…` 链接。

**结果**：`references_gbt.md` 的 `[4]` 与正文 `[4]` 指向同一条；未引用的 Sample 单列；
APA 行可直接导入文献管理器。

### 写作09 · 方法与实验（平台 62.67）

**症状**：参数表里「同一根旋钮」出现三行（1150 设定 / 1140 读数 / 1160 修正）；两个
密度值 96.1% 与 94.8% 在方法文档里完全消失，复现清单却写「2/8 可确认、其余 8 项缺失」
（2+8≠8）。

**根因**

1. 去重键是 `(value, unit)`，同一参数的不同取值天然是三行。
2. `_parsed_steps()` 只认关键词表与 `GENERIC_STEP`，`11:05 pellet A removed, density 96.1%`
   两样都不命中，整行被丢弃。
3. 结论句把 `len(gaps)`（缺口条数）当成「清单剩余项」，而 `missing` 里还含清单外的条目。

**修复**

- 新增旋钮级合并：同一参数的过程读数折叠进设定值行的 note（`同一参数的过程读数：…`），
  设定值与修正值保留两行并加 `（设定值）`/`（修正后）` 标签——既不重复，也不「取一个数了事」。
- 未被任何步骤认领的带时间戳+数值行，挂到时间上最近的前一步作 `- 结果：…`，不再丢。
- 复现结论改为 `found/len(items)` + 剩余项 + （另有 N 条清单外缺口），算术自洽。
- `params.csv` 的 `target` 取所属步骤名、`source` 取记录行，不再是两列空白。

### 写作02 · 润色（平台 64.67）

**症状**：`revised.md` 把稿件标题 `# Draft` 删掉了；结尾没有换行；参考文献与公式在
重排时被整段跳过。

**根因**：术语统一分支为绕开「`# Draft` 挡住主谓一致」把标题整行 `re.sub` 掉且没放回；
非正文块在拼装循环里被 `continue`。

**修复**：标题先摘下、跑完一致性检查再装回；`reference/formula/table/caption` 块按原样
保留；输出补行尾换行；另出 `polish_audit.md` 逐句记录「已改动/未改动 + 理由」，
回答「34 句只改 2 句」这类质疑——未改动是逐句比对后的结论。

### 写作13 · LaTeX（平台 63.67）

**症状**：`compile.attempted: false` 时交付物只有一张改动表，没有任何可复核的证据。

**修复**：`fix_report.md` 增「## 编译状态」「复现编译命令」（`pdflatex → bibtex → pdflatex ×2`
逐条可执行）与「## 静态检查」七项结果表（环境配对、花括号、`\cite` 键是否在 `.bib`、
`\ref` 是否有 `\label`、命令所需宏包、tabular 列数 vs 数据列数）。未编译时明确写
「本轮交付源码与静态检查结论，PDF 需在装有 TeX 的机器上生成」。

### 写作08 · 引言（平台 64）

**症状**：`background.md` 里一半句子在描述写作本身（「材料没有给出数据规模，这里不补」
「背景仅限问题陈述本身」）；`gap.md` 说「材料没有给出空白」，而简报原文就写着
`Gap: reports disagree on whether …`；`contributions.md` 只有一句抄来的话；四篇文献的
数字一个都没进背景段。

**修复**

- `elab()` 全部改为陈述研究内容：分歧两侧、每组自己的报告值、两组测量对象不同、
  材料给出的条件；删掉「本段只…」「这里不补…」这类自述句。
- `derived_gap` 增加「简报原句」分支：照录 `Gap:` 句 + 拆成两个可检验选项 + 分歧随
  哪个量变化。
- 无贡献句时，从「研究的是什么 + 两个被引的对立说法 + 分歧所依赖的条件」派生三条，
  不新增事实。
- 证据锚点改按**原始句子**匹配（原先用改写后的句子比块文本，5 条只锚上 1 条），
  并加时间戳/长前缀回退；`H_W08_intro` 证据 1/5 → 5/5。
- `draft.rules.min_words_per_paragraph` 改为**实际达成值**，另报 120 词目标——不再出现
  「声明 120 却只有 55 词」的自相矛盾。

### 阅读14 · Nanopub（平台 70.33）

**症状**：只有 assertion / provenance / evidence，缺 `premise`（前提）与 `por`（方法材料）。

**修复**：`_np_premise()` 从原句的限定小句提取前提（`up to 1150 C`、`below 1100 C`），
在因果词处截断；`_np_por()` 取原句实际点名的仪器与操作。任一断言缺这两项时，状态
降为 `partial` 并写明原因，不补造条件。

### 阅读03 · 翻译（平台 70）

**症状**：未见过的摘要十行全是「（未译：等待 Agent 写入 fill.json）」。

**修复**：`translations.draft()` 增加句式模板层（`X was measured by Y` /
`X increases with Y` / `X reaches A at B` / `X is attributed to Y` /
`We find that …` / `X was observed in Y`），术语表映射实词，数字、单位、化学式
**原样保留**；只有当整句不再残留英文词时才采用，否则仍留空——半译半英比留空更糟。
直译段落记 `translation_origin: "pattern"`，`untranslated.csv` 单列「术语直译（需人工校订）」
一行，状态保持 `partial` 并注明。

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
