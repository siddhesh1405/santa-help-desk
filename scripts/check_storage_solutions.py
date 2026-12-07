"""Validate section 5's reference answers in the scaffold's actual module namespaces.

Only this test process receives the solution methods; attendee source files stay as exercises.
Run through the Makefile so PYTHONPATH selects the scaffold before importing santa_line.
"""

import ast
from pathlib import Path

import pytest
import santa_line
import santa_line.storage.mongo as mongo
import santa_line.storage.mongo_facts as mongo_facts

ROOT = Path(__file__).resolve().parents[1]


def install_answers(module, cls, source, methods):
    tree = ast.parse(source.read_text())
    class_node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls.__name__)
    for method in methods:
        node = next(node for node in class_node.body if isinstance(node, ast.AsyncFunctionDef) and node.name == method)
        namespace = dict(vars(module))
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
        setattr(cls, method, namespace[method])


if __name__ == "__main__":
    assert Path(santa_line.__file__).resolve().is_relative_to(ROOT / "build"), "Use make check-storage-solutions"
    install_answers(mongo, mongo.MongoRepository, ROOT / "santa_line/storage/mongo.py",
                    ["_ensure_person", "add_wishes", "remove_wish"])
    install_answers(mongo_facts, mongo_facts.MongoFacts, ROOT / "santa_line/storage/mongo_facts.py",
                    ["remember_fact", "_vector_recall"])
    print("Checking the scaffold with section 5 solution methods applied in this test process.")
    raise SystemExit(pytest.main(["-q", "-m", "section5"]))
