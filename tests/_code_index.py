"""
tests/_code_index.py
Shared static code AST, source, and bytecode index with LRU caching for test suite (R32 T7).
Eliminates redundant disk I/O and AST parsing across multiple static hygiene tests.
"""
import ast
import functools
import glob
import marshal
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@functools.lru_cache(maxsize=None)
def py_ast(rel_path: str) -> ast.AST:
    full_path = os.path.join(ROOT, rel_path)
    with open(full_path, "r", encoding="utf-8") as f:
        return ast.parse(f.read(), filename=rel_path)


@functools.lru_cache(maxsize=None)
def py_source(rel_path: str) -> str:
    full_path = os.path.join(ROOT, rel_path)
    with open(full_path, "r", encoding="utf-8") as f:
        return f.read()


@functools.lru_cache(maxsize=None)
def pyc_code(rel_path: str):
    full_path = os.path.join(ROOT, rel_path)
    with open(full_path, "rb") as f:
        f.read(16)
        return marshal.load(f)


@functools.lru_cache(maxsize=None)
def files(pattern: str) -> tuple:
    matches = glob.glob(os.path.join(ROOT, pattern), recursive=True)
    return tuple(sorted(os.path.relpath(p, ROOT) for p in matches))
