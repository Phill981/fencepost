"""``fencepost`` command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from fencepost_cli import __version__
from fencepost_cli.classify import Classifier
from fencepost_cli.parsers import FORMATS, iter_records, open_text
from fencepost_cli.report import DEFAULT_TOP, Analysis, render_text, to_json, use_color


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fencepost",
        description=(
            "Who is crawling me? Reads nginx/Apache, Vercel/CDN JSON and Caddy access logs "
            "and names the AI crawlers, search engines, raw tools and impersonators in them. "
            "Offline: no account, no network."
        ),
    )
    parser.add_argument(
        "files",
        nargs="*",
        default=["-"],
        metavar="FILE",
        help="log files (.gz is fine); '-' or nothing reads stdin",
    )
    parser.add_argument(
        "--format",
        choices=("auto", *FORMATS),
        default="auto",
        help="log format (default: auto-detect per file)",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument(
        "--top",
        type=int,
        default=None,
        metavar="N",
        help=f"rows per section (default {DEFAULT_TOP}; --json lists everything unless set)",
    )
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="ANSI colors (auto: only on a terminal and when NO_COLOR is unset)",
    )
    parser.add_argument(
        "--quiet-footer", action="store_true", help="drop the one-line Fencepost pointer"
    )
    parser.add_argument("--version", action="version", version=f"fencepost-cli {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.top is not None and args.top < 1:
        print("fencepost: --top must be at least 1", file=sys.stderr)
        return 2
    if not args.files:
        args.files = ["-"]
    if args.files == ["-"] and sys.stdin.isatty():
        build_parser().print_usage(sys.stderr)
        print("fencepost: give a log file, or pipe one in (e.g. docker logs web 2>&1 | fencepost)",
              file=sys.stderr)
        return 2

    analysis = Analysis(Classifier())
    fmt = None if args.format == "auto" else args.format
    for path in args.files:
        name = "stdin" if path == "-" else path
        try:
            stream = open_text(path)
        except OSError as exc:
            print(f"fencepost: {name}: {exc.strerror or exc}", file=sys.stderr)
            return 2
        try:
            with stream:
                stats, records = iter_records(stream, name, fmt)
                analysis.add_source(stats, records)
        except (OSError, EOFError) as exc:
            # e.g. a truncated .gz: keep what was read so far
            print(f"fencepost: {name}: stopped early: {exc}", file=sys.stderr)
        except KeyboardInterrupt:
            print("fencepost: interrupted, reporting what was read", file=sys.stderr)
            break

    try:
        if args.json:
            json.dump(to_json(analysis, top=args.top), sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            sys.stdout.write(
                render_text(
                    analysis,
                    color=use_color(args.color, sys.stdout),
                    top=args.top,
                    footer=not args.quiet_footer,
                )
            )
        sys.stdout.flush()
    except BrokenPipeError:  # `fencepost x.log | head`
        return 0
    return 0 if analysis.requests else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
