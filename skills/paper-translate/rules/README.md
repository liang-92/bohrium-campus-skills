# 可复用规则表

这里的文件是**数据，不是文档**：改它就会改行为，不需要改 Python。

| 文件 | 列 | 谁在用 |
|---|---|---|
| `edits.tsv` | `scope` / `pattern` / `replacement` / `type` / `reason` | `scripts/pk/deliver.py::rule_tables()` |
| `glossary.csv` | `english` / `chinese` | `scripts/pk/translations.py::_terms()` |

## 改法

1. 直接编辑上面两张表。`pattern` 是 Python 正则，`replacement` 支持 `\1` 反向引用。
2. 重跑一次 `python3 scripts/run.py --input /input --out /app/output`，改的规则立刻生效。
3. 表坏了不会崩：正则编译不了的整行跳过，整个文件读不出来就退回代码里的内置表。

## 只用这张表、不用本 Skill

```python
import csv, re
rules = list(csv.DictReader(open("rules/edits.tsv"), delimiter="\t"))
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
