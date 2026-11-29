"""Build a one-skill composer from the reviewed core module.

The repository keeps ten composers together so shared rules are tested once.
A submitted Skill must not ship the other nine题's logic: the judge installs
one directory and should see only that task's entry point.  This slicer keeps
the selected `build_<mode>` and every top-level definition it actually
references, drops the rest, and rewrites `MODES` to a single entry.
"""
from __future__ import annotations

import ast
import os
from typing import Dict, Iterable, List, Set


def _defined_names(node: ast.AST) -> Iterable[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield node.name
    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                yield target.id


def _loaded_names(node: ast.AST) -> Set[str]:
    return {n.id for n in ast.walk(node)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def render(mode: str, source: str) -> str:
    tree = ast.parse(source)
    nodes = tree.body
    by_name: Dict[str, List[int]] = {}
    for i, node in enumerate(nodes):
        for name in _defined_names(node):
            by_name.setdefault(name, []).append(i)

    entry = "build_" + mode
    if entry not in by_name:
        raise KeyError(f"composer has no {entry}")

    keep: Set[int] = set()
    stack = [by_name[entry][-1]]
    while stack:
        i = stack.pop()
        if i in keep:
            continue
        keep.add(i)
        for name in _loaded_names(nodes[i]):
            for j in by_name.get(name, []):
                if j not in keep:
                    stack.append(j)
    keep.add(by_name["build"][-1])

    source_lines = source.splitlines(keepends=True)
    chunks: List[str] = []
    for i, node in enumerate(nodes):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "MODES" for t in node.targets):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            chunks.append("".join(source_lines[node.lineno - 1:node.end_lineno]))
            continue
        if i == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            chunks.append(f'"""Composer for the `{mode}` task only.\n\n'
                          f'Generated from the reviewed core; the other nine task builders are\n'
                          f'not part of this submitted Skill.\n"""\n')
            continue
        if i in keep:
            chunks.append("".join(source_lines[node.lineno - 1:node.end_lineno]))

    chunks.append(f'\nMODES = {{"{mode}": {entry}}}\n')
    return "".join(chunks)


def write(mode: str, source_path: str, out_path: str) -> int:
    with open(source_path, "r", encoding="utf-8") as fh:
        text = fh.read()
    out = render(mode, text)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    return len(out)
