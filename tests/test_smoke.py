import subprocess
import sys

import clefcore
from clefcore.interface.cli import main


def test_version_and_help(capsys):
    assert clefcore.__version__
    assert main([]) == 0
    assert "usage: clefcore" in capsys.readouterr().out


def test_core_imports_nothing_outside_the_standard_library():
    code = ("import sys; before = set(sys.modules); import clefcore, clefcore.interface.cli; "
            "third = sorted(m for m in set(sys.modules) - before if m.split('.')[0] not in sys.stdlib_module_names "
            "and not m.startswith('clefcore')); print(third)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, encoding="utf-8").stdout
    assert out.strip() == "[]"
