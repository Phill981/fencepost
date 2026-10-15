"""Shared fixtures: the Go model-check binary (built once, when go exists)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

DECIDE = Path(__file__).resolve().parents[2] / "decide"


def _go() -> str | None:
    return shutil.which("go") or next(
        (p for p in ("/opt/homebrew/bin/go", "/usr/local/go/bin/go") if os.path.exists(p)), None
    )


@pytest.fixture(scope="session")
def model_check(tmp_path_factory) -> Path:
    """Path to a freshly built cmd/model-check, or skip when go is unavailable."""
    go = _go()
    if go is None or not (DECIDE / "go.mod").exists():
        pytest.skip("go toolchain or services/decide not available")
    out = tmp_path_factory.mktemp("bin") / "model-check"
    subprocess.run([go, "build", "-o", str(out), "./cmd/model-check"], cwd=DECIDE, check=True)
    return out
