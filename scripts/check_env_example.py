#!/usr/bin/env python3
"""Fail when server/*.py reads an environment variable that server/.env.example lacks.

Usage: python3 scripts/check_env_example.py
"""
import ast
import re
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent / "server"
SKIP = {"tests", "venv", ".venv", "node_modules"}
DYNAMIC = None  # a variable whose name is not a plain string


def _is_environ(node):
    """`os.environ`, or `environ` after `from os import environ`. Not `request.environ`."""
    if isinstance(node, ast.Attribute):
        return node.attr == "environ" and isinstance(node.value, ast.Name) and node.value.id == "os"
    return isinstance(node, ast.Name) and node.id == "environ"


def _is_getenv(node):
    if isinstance(node, ast.Attribute):
        return node.attr == "getenv" and isinstance(node.value, ast.Name) and node.value.id == "os"
    return isinstance(node, ast.Name) and node.id == "getenv"


def find_reads(source):
    """Yield (line, variable name or DYNAMIC) for each environment read."""
    for node in ast.walk(ast.parse(source)):
        key = None
        if isinstance(node, ast.Subscript) and _is_environ(node.value):
            key = node.slice
        elif isinstance(node, ast.Call) and node.args and (
            _is_getenv(node.func)
            or (isinstance(node.func, ast.Attribute) and _is_environ(node.func.value)
                and node.func.attr in ("get", "pop", "setdefault"))
        ):
            key = node.args[0]
        elif isinstance(node, ast.Compare) and any(_is_environ(c) for c in node.comparators):
            key = node.left
        if key is not None:
            is_text = isinstance(key, ast.Constant) and isinstance(key.value, str)
            yield node.lineno, key.value if is_text else DYNAMIC


def main():
    example = SERVER / ".env.example"
    listed = set(re.findall(r"^([A-Za-z_]\w*)=", example.read_text(), re.M))
    read, problems = set(), []
    for path in sorted(SERVER.rglob("*.py")):
        relative = path.relative_to(SERVER)
        if SKIP & set(relative.parts):
            continue
        for line, name in find_reads(path.read_text()):
            if name is DYNAMIC:
                problems.append(f"server/{relative}:{line}: variable name is not a plain string, so it can't be checked")
                continue
            read.add(name)
            if name not in listed:
                problems.append(f"server/{relative}:{line}: {name} is missing from server/.env.example")
    problems += [f"server/.env.example: {name} is listed but no code reads it" for name in sorted(listed - read)]
    if problems:
        print("\n".join(problems))
        return 1
    print(f"server/.env.example lists all {len(read)} variables the server reads.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
