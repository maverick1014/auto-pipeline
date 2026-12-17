"""Guard: every agent_* module a COPY_BIN file imports is also in COPY_BIN.

The trimmed test plugin (tests/scripthelp.py) copies only the COPY_BIN files.
A bin file that imports an agent_* module missing from the list fails with
ModuleNotFoundError in every test that builds the plugin. An import inside
try/except ImportError (or ModuleNotFoundError) is optional and skipped.
"""
import ast
import os
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
import scripthelp  # noqa: E402


def _guarded(handlers):
    for h in handlers:
        if h.type is None:
            return True
        t = h.type
        names = [getattr(n, "id", getattr(n, "attr", ""))
                 for n in (t.elts if isinstance(t, ast.Tuple) else [t])]
        if {"ImportError", "ModuleNotFoundError", "Exception"} & set(names):
            return True
    return False


def agent_imports(path):
    """Return the set of unguarded agent_* module names a python file imports."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    found = set()

    def walk(node, guarded):
        if isinstance(node, ast.Try):
            g = guarded or _guarded(node.handlers)
            for c in node.body:
                walk(c, g)
            for c in node.handlers + node.orelse + node.finalbody:
                walk(c, guarded)
            return
        if isinstance(node, ast.Import) and not guarded:
            for a in node.names:
                if a.name.split(".")[0].startswith("agent_"):
                    found.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and not guarded and node.level == 0:
            if node.module and node.module.split(".")[0].startswith("agent_"):
                found.add(node.module.split(".")[0])
        for c in ast.iter_child_nodes(node):
            walk(c, guarded)

    walk(tree, False)
    return found


class CopyBinImports(unittest.TestCase):
    def test_every_agent_import_is_copied(self):
        have = {n[:-3] for n in scripthelp.COPY_BIN if n.endswith(".py")}
        missing = {}
        for name in scripthelp.COPY_BIN:
            src = os.path.join(scripthelp.BIN, name)
            if not name.endswith(".py") or not os.path.exists(src):
                continue
            for mod in agent_imports(src):
                if mod not in have:
                    missing.setdefault(mod, []).append(name)
        self.assertEqual(
            {}, missing,
            "add to COPY_BIN in tests/scripthelp.py (module: imported by): %r" % missing)

    def test_guarded_import_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.py")
            with open(p, "w") as fh:
                fh.write("import agent_a\ntry:\n    import agent_b\nexcept ImportError:\n    agent_b = None\nfrom agent_c import y\n")
            self.assertEqual({"agent_a", "agent_c"}, agent_imports(p))


if __name__ == "__main__":
    unittest.main()
