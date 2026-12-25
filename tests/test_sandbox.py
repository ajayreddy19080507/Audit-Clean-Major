import time
import unittest

from auditclean_core import Frame
from experiments.llm.sandbox import SandboxError, check_code, run_cells

HDR = "def transform(value, row):\n"
BAD = {
    "import os": "import os\n" + HDR + "    return value",
    "import sys": "import sys\n" + HDR + "    return value",
    "import subprocess": "import subprocess\n" + HDR + "    return value",
    "import socket": "import socket\n" + HDR + "    return value",
    "import builtins": "import builtins\n" + HDR + "    return value",
    "from os import path": "from os import path\n" + HDR + "    return value",
    "from re import *": "from re import *\n" + HDR + "    return value",
    "relative import": "from . import x\n" + HDR + "    return value",
    "__import__": HDR + "    return __import__('os').getcwd()",
    "open": HDR + "    return open('/etc/passwd').read()",
    "eval": HDR + "    return eval('1+1')",
    "exec": HDR + "    exec('x=1')\n    return value",
    "compile": HDR + "    compile('1', 'a', 'eval')\n    return value",
    "getattr": HDR + "    return getattr(value, 'upper')()",
    "setattr": HDR + "    setattr(row, 'x', 1)\n    return value",
    "globals": HDR + "    return str(globals())",
    "dunder class": HDR + "    return str(().__class__)",
    "dunder walk": HDR + "    return str(().__class__.__bases__[0].__subclasses__())",
    "dunder name": HDR + "    return str(__builtins__)",
    "format trick": HDR + "    return '{0.__class__}'.format(value)",
    "fstring dunder": HDR + "    return f'{value.__class__}'",
    "generator frame": HDR + "    g = (x for x in [1])\n    return str(g.gi_frame.f_globals)",
    "global stmt": "x = 1\n" + HDR + "    global x\n    return value",
    "class def": "class A:\n    pass\n" + HDR + "    return value",
    "with stmt": HDR + "    with value as v:\n        pass\n    return value",
    "decorator": "def d(f):\n    return f\n@d\n" + HDR + "    return value",
    "yield": HDR + "    yield value",
    "lambda dunder": HDR + "    return (lambda: ().__class__)()",
    "top-level call": "print('hi')\n" + HDR + "    return value",
    "wrong signature": "def transform(value):\n    return value",
    "extra args": "def transform(value, row, extra=1):\n    return value",
    "no transform": "def other(value, row):\n    return value",
    "syntax error": HDR + "    return (",
    "type()": HDR + "    return str(type(value))",
    "too long": HDR + "    return value  # " + "x" * 5000,
}
GOOD = {
    "strip": HDR + "    return value.strip()",
    "regex": "import re\n" + HDR + "    return re.sub(r'\\D', '', value)[-10:]",
    "row lookup": HDR + "    return value.upper() if row.get('State') else value",
    "helper + const": "MAP = {'cse': 'Computer Science'}\ndef _norm(s):\n    return s.strip().lower()\n" + HDR + "    return MAP.get(_norm(value), value)",
    "datetime": "import datetime\n" + HDR + "    return value",
    "try/except": HDR + "    try:\n        return str(int(value))\n    except ValueError:\n        return value",
}


class AstTests(unittest.TestCase):
    def test_malicious_payloads_are_rejected(self):
        self.assertGreaterEqual(len(BAD), 30)
        for name, code in BAD.items():
            with self.subTest(name):
                with self.assertRaises(SandboxError):
                    check_code(code)

    def test_legitimate_code_is_accepted(self):
        for name, code in GOOD.items():
            with self.subTest(name):
                check_code(code)


class RuntimeTests(unittest.TestCase):
    F = Frame.from_rows(["a", "b"], [[" x ", "1"], ["y ", "2"]])

    def test_runs_and_uses_row_context(self):
        self.assertEqual(run_cells(GOOD["strip"], self.F, (0,)), ["x", "y"])
        self.assertEqual(run_cells(HDR + "    return row['b'] + value", self.F, (0,)), ["1 x ", "2y "])

    def test_infinite_loop_is_killed(self):
        t = time.time()
        with self.assertRaises(SandboxError) as cm:
            run_cells(HDR + "    while True:\n        pass", self.F, (0,), timeout=2)
        self.assertEqual(cm.exception.kind, "timeout")
        self.assertLess(time.time() - t, 6)

    def test_memory_bomb_is_contained(self):
        with self.assertRaises(SandboxError):
            run_cells(HDR + "    x = 'a' * (10 ** 11)\n    return x", self.F, (0,), timeout=10, mem_mb=256)

    def test_recursion_bomb_is_contained(self):
        with self.assertRaises(SandboxError):
            run_cells("def f(n):\n    return f(n + 1)\n" + HDR + "    return str(f(0))", self.F, (0,), timeout=10)

    def test_non_string_return_is_an_error(self):
        with self.assertRaises(SandboxError):
            run_cells(HDR + "    return 5", self.F, (0,))

    def test_runtime_error_is_reported(self):
        with self.assertRaises(SandboxError) as cm:
            run_cells(HDR + "    return str(1 / 0)", self.F, (0,))
        self.assertEqual(cm.exception.kind, "runtime")

    def test_allowed_import_works_at_runtime(self):
        self.assertEqual(run_cells("import re\n" + HDR + "    return re.sub('x', 'z', value)", self.F, (0,)), [" z ", "y "])


if __name__ == "__main__":
    unittest.main()
