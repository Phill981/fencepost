"""Command-line entry point: ``python -m fencepost_bots.updater``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fencepost_bots.updater import update


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m fencepost_bots.updater",
        description="Refresh published IP ranges in bots.json and bump the table version.",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=Path("bots.json"),
        help="path to bots.json (default: ./bots.json)",
    )
    parser.add_argument(
        "--changelog",
        type=Path,
        default=None,
        help="path to CHANGELOG.md (default: next to bots.json)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would change without writing anything",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = update(args.file, changelog_path=args.changelog, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for diff in result.diffs:
        print(f"{diff.id}: +{len(diff.added)} ranges, -{len(diff.removed)} ranges")
    for entry_id, error in sorted(result.errors.items()):
        print(f"{entry_id}: fetch failed ({error})", file=sys.stderr)

    if result.changed:
        action = "would bump" if args.dry_run else "bumped"
        print(f"{action} {result.old_version} -> {result.new_version}")
    else:
        print(f"no changes ({result.old_version})")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
