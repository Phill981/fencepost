"""Copy packages/bots/bots.json into the CLI package (or check it is in sync).

    uv run python scripts/sync_bots.py          # copy
    uv run python scripts/sync_bots.py --check  # exit 1 when the copy drifted
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / "bots" / "bots.json"
TARGET = HERE.parent / "src" / "fencepost_cli" / "data" / "bots.json"


def in_sync() -> bool:
    return TARGET.exists() and SOURCE.read_bytes() == TARGET.read_bytes()


def main(argv: list[str]) -> int:
    if not SOURCE.exists():
        print(f"source table not found: {SOURCE}", file=sys.stderr)
        return 2
    if "--check" in argv:
        if in_sync():
            print("bots.json is in sync")
            return 0
        print(f"{TARGET} drifted from {SOURCE}; run scripts/sync_bots.py", file=sys.stderr)
        return 1
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SOURCE, TARGET)
    print(f"copied {SOURCE} -> {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
