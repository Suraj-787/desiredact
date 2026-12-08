"""Runs the extension's JavaScript unit tests (tests/js/) under pytest. Needs Node 18+."""

import shutil
import subprocess
from pathlib import Path

import pytest

JS_TESTS = Path(__file__).parent / "js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_extension_js():
    files = sorted(str(p) for p in JS_TESTS.glob("*.test.js"))
    assert files
    proc = subprocess.run(["node", "--test", *files], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
