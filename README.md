# Bohrium Campus Skills · 论文阅读与写作的十个小工具

面向「玻尔校园挑战赛 · 北京化工大学站」第一期十道赛题的 Skill 包集合。十道题各自对应一个独立 Skill；每个 Skill 自包含、可单独安装，不引用仓库里的其他 Skill。

十个 Skill 共用一套确定性方法：先把 PDF 还原成带页码、块号与坐标的结构，再由各自题型的组装器把结构转成契约字段。所有结论都能回到 `p07-b012` 这样的锚点。

> 这些 Skill 是给 Agent 用的：`SKILL.md` 说明何时触发、怎么调、输出什么、失败怎么办；`scripts/` 里是真正干活、可离线运行的代码。

## 一、共同方法

1. **结构先于抽取**。PDF 先经过后端读取、页面分区、栏序恢复、页眉页脚剔除，形成稳定的 block 序列；后续章节、表格、公式、参考文献都以 block 为最小单位。
2. **证据先行**。每个结论必须能指向 `page`、`block`、`quote`；读不出来时写进 `uncertainty`，不用合理猜测补齐。
3. **确定性优先**。版面、编号、字段一致性、格式转换用规则完成；翻译、改写、措辞等判断类工作交给 Agent。同一个输入重复运行，结构结果保持一致。
4. **失败可见**。加密 PDF、无文字层扫描件、乱码字体、页码错乱、图片型表格、缺失输入都写进 `coverage` 或 `uncertainty`，不静默降级。
5. **契约逐字照抄**。`case.json` 的 `output_contract` 声明什么字段，`result.json` 就输出什么字段；不增删、不改名。契约外的切片留在 `payload.json`。

## 二、十个 Skill 的方法

| # | Skill | 对应赛题 | 方法 |
|---|---|---|---|
| 1 | [`paper-parse`](skills/paper-parse/SKILL.md) | 阅读01 文献文档解析 | 递归 XY-cut 恢复双栏阅读顺序；按位置、跨页重复、旋转文本与 stamp 规则剔除页眉页脚；表格用引擎结构加行间隙兜底；公式、图、参考文献分别建索引；扫描件走 OCR 并标注 OCR 来源；另做重复页、印刷页码缺口与页眉断点的独立审计。 |
| 2 | [`paper-translate`](skills/paper-translate/SKILL.md) | 阅读03 文献翻译 | 按块切段，保护数字、单位、引用、LaTeX 与专名；先生成锁定术语表，再逐段翻译；译后核对术语出现次数与受保护令牌，未译段落单列。 |
| 3 | [`paper-notes`](skills/paper-notes/SKILL.md) | 阅读10 文献总结与结构化笔记 | 从摘要、方法、结果、结论中抽论文卡片；按章节生成笔记；把定义句、数值、冲突值整理成知识点；冲突并列保留并注明两种说法。 |
| 4 | [`paper-nanopub`](skills/paper-nanopub/SKILL.md) | 阅读14 Nanopublication | 把结论句拆成原子断言；每条断言带最小引文、页码、块号与 provenance；区分过宽、因果越界、证据不足等旗标，并按证据强度校准置信度。 |
| 5 | [`paper-kg`](skills/paper-kg/SKILL.md) | 阅读15 文献知识图谱构建 | 先抽实体并归并同义写法；再用句内线索动词抽关系；关系必须能指回原句；输出实体表、关系表、别名组与查询答案。 |
| 6 | [`paper-polish`](skills/paper-polish/SKILL.md) | 写作02 学术语言润色 | 句级体检长句、被动、强化词、绝对断言、缩写与术语变体；改写时锁定数字、单位、引用与专名；终稿与 `changes.csv` 逐条同源，保留修改理由。 |
| 7 | [`paper-refs`](skills/paper-refs/SKILL.md) | 写作04 参考文献与引用管理 | 解析 bib/正文条目；按 DOI、题名、年卷期识别重复；核对正文引用与条目一一对应；按 GB/T 7714 或 APA 渲染，缺字段写进 `field_report`。 |
| 8 | [`paper-intro`](skills/paper-intro/SKILL.md) | 写作08 引言与相关工作写作 | 先抽材料中的事实、引用与自述局限；再组问题、空白、本文如何回应三段式；每个事实与引用带块锚点；材料没有的数值不写入。 |
| 9 | [`paper-methods`](skills/paper-methods/SKILL.md) | 写作09 方法与实验章节写作 | 按日志时间顺序切阶段；识别操作、输入物料、输出产物、判断条件；参数按名称、数值、单位分列；只报日志明确写出的产物，不套用固定工序模板。 |
| 10 | [`paper-latex`](skills/paper-latex/SKILL.md) | 写作13 LaTeX 写作与编译 | 静态检查环境、括号、列数、引用与标签；能修的直接修，不能修的写诊断；用 TeX 工具链真实编译，记录尝试、错误与修复；中文文档走 ctex/xelatex。 |

## 三、运行方式

单个 Skill 只依赖自己的目录：

```bash
python3 skills/paper-parse/scripts/run.py --input ./case --out ./out
python3 skills/paper-parse/scripts/verify.py --out ./out --kind generic
```

平台运行时通常直接：

```bash
python3 scripts/run.py --input /input --out /app/output
```

`case` 目录的约定与平台一致：`case.json`、`task.md`、`*.pdf`，可选其他材料（docx / tex / bib / csv / json / md）。

## 四、结果契约

`result.json` 按 `case.json` 的 `output_contract` 组装。字段名逐字照抄，类型由契约决定。

| 情形 | 落地方式 |
|---|---|
| 组装器切片里已有同名键 | 原值输出，`field_status.<字段>.method = "exact"` |
| 字段名是普通文献名词（`equations` / `citations` / `full_text_blocks`） | 路由到对应切片，`method = "alias:formulas"`，用了哪条规则写在结果里 |
| 字段是任务型输出（`answers` / `summary`） | 用本题型自己的发现兜底，`method = "fallback:…"`，置信度按证据强度给 |
| 本题型确实产不出 | 保留原 key，输出契约类型的空值，`method = "unsupported"`，并写入 `uncertainty.missing` |

字段值为空时，`field_status` 会标 `empty: true`。空列表可能是真的没有，也可能是没读到；区别放在 `confidence` 与 `why_empty` 上。

## 五、目录

```text
core/paperkit/        内核：PDF 后端、版面、结构、证据、结果
core/compose_all.py   十种题型的组装器（纯规则，无网络）
core/run.py           入口脚本（每个 Skill 里都有一份）
core/ab.py            对照两次运行，出 ab_report.md（每个 Skill 里都有一份）
tools/build_skills.py 从 core 生成十个独立 Skill 包
skills/<slug>/        提交物：SKILL.md + README + scripts + rules + environment + examples
```

每个 `skills/<slug>/` 都是自包含的：平台只安装提交目录，所以 `scripts/pk/` 是内核的副本，不依赖仓库其他部分。十个包之间没有 import、没有共享运行时路径；可以单独复制、单独安装、单独运行。

### 可以直接拿走用的东西

| 资产 | 位置 | 拿走做什么 |
|---|---|---|
| 228 条改稿规则 | `skills/paper-polish/rules/edits.tsv` | 五列（scope/pattern/replacement/type/reason），`csv` 读进来逐条 `re.sub` 就是你的润色规则表；运行时真读这份文件，改表即改行为 |
| 78 条英中术语 | `skills/paper-translate/rules/glossary.csv` | 两列对照，可以并进你自己的翻译记忆 |
| 字符账本与版面审计 | `skills/paper-parse/scripts/verify.py` | 重开 PDF 复核引句、表格单元格、字符覆盖率，用来检查任何「抽完的文本」有没有丢字 |
| A/B 计量 | `skills/*/scripts/ab.py` | 同一段代码在两个输出目录上重算十一行指标，出 `ab_report.md`；不依赖本仓库的产物格式 |

## 六、适用边界

只处理学术 PDF（论文、预印本、技术报告）；海报、竖排、手写不在范围。图表只做结构识别（位置、题注、表格行列），不解释科学含义。参考文献不联网核验真实性，只做结构一致性与格式。翻译、润色、写作类由脚本给出分段、术语表与问题清单，文字由 Agent 完成。

## 七、许可

MIT，见 [LICENSE](LICENSE)。
