from __future__ import annotations

import ast
from pathlib import Path
import sys


def inspect(path: Path) -> list[str]:
    problems = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Subscript):
            index = node.slice
            if (
                isinstance(index, ast.BinOp)
                and isinstance(index.op, ast.FloorDiv)
                and isinstance(index.left, ast.Call)
                and isinstance(index.left.func, ast.Name)
                and index.left.func.id == "len"
                and isinstance(index.right, ast.Constant)
                and index.right.value == 2
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "sorted"
            ):
                problems.append(f"{path}:{node.lineno}: use statistics.median for odd and even samples")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"head", "tail"}:
            for call in ast.walk(node.func.value):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "sort_values":
                    if not any(kw.arg == "kind" and isinstance(kw.value, ast.Constant)
                               and kw.value.value in {"stable", "mergesort"} for kw in call.keywords):
                        problems.append(f"{path}:{call.lineno}: use a stable sort before taking a subset")
    return problems


if __name__ == "__main__":
    errors = [err for path in sorted(Path("scripts").glob("*.py")) for err in inspect(path)]
    for error in errors:
        print(error, file=sys.stderr)
    sys.exit(int(bool(errors)))
