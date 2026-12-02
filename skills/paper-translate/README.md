# Paper Translate — 阅读03 文献翻译

文献翻译 / 中英对照 / 术语一致性 / 翻译质检；逐段翻译并锁定术语表，数字、单位、引用编号原样保留，输出翻译核验报告。

- 版本：1.0.0 · 许可：MIT
- 上游：https://github.com/liang-92/bohrium-campus-skills/tree/main/skills/paper-translate
- 运行：Python 3.9+，只用标准库；装 `pymupdf` 最好，没有就自动降级
- 适用：任务要求翻译论文/摘要/章节，并要求术语统一、可回看原文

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
| `rules/glossary.csv` | 英中术语对照表，运行时真读这张表 | 是（并进你自己的翻译记忆即可） |

## 三十秒跑通

```bash
cd "$(dirname "${BASH_SOURCE[0]:-$0}")"   # 本包根目录（bash/zsh 均可用）
python3 scripts/run.py --probe            # 先看这台机器有什么
python3 scripts/run.py --input /input --out /app/output
python3 scripts/verify.py --out /app/output --kind translate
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
