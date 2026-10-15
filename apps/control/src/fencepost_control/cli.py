"""``fencepost-control`` command line.

    fencepost-control emails list
    fencepost-control emails preview <name>|all [--out DIR] [--env]

``preview`` renders sample data through the real templates and writes
``<name>.html`` plus ``<name>.txt`` (subject on the first line) to ``--out``,
and an ``index.html`` linking them all. Nothing is ever sent.
"""

import argparse
import html
import sys
from pathlib import Path

from fencepost_control.config import get_settings
from fencepost_control.emails.samples import SAMPLES, preview_settings, render_sample


def _write_index(out: Path, names: list[str]) -> Path:
    rows = "\n".join(
        f'<li><a href="{n}.html">{html.escape(n)}</a> · <a href="{n}.txt">text</a></li>'
        for n in names
    )
    path = out / "index.html"
    path.write_text(
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Fencepost emails</title>'
        '</head><body style="font-family:system-ui;margin:32px"><h1>Email previews</h1>'
        f"<ul>{rows}</ul></body></html>\n",
        encoding="utf-8",
    )
    return path


def preview(names: list[str], out: Path, use_env: bool) -> list[Path]:
    settings = get_settings() if use_env else preview_settings()
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in names:
        mail = render_sample(name, settings)
        html_path = out / f"{name}.html"
        html_path.write_text(mail.html, encoding="utf-8")
        (out / f"{name}.txt").write_text(f"Subject: {mail.subject}\n\n{mail.text}", "utf-8")
        written.append(html_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fencepost-control")
    sub = parser.add_subparsers(dest="group", required=True)
    emails = sub.add_parser("emails", help="email templates").add_subparsers(
        dest="command", required=True
    )
    emails.add_parser("list", help="list the previewable emails")
    prev = emails.add_parser("preview", help="render sample emails to HTML + text files")
    prev.add_argument("name", help="a name from `emails list`, or `all`")
    prev.add_argument("--out", default="email-previews", help="output directory")
    prev.add_argument(
        "--env",
        action="store_true",
        help="use the FENCEPOST_* environment (company details, URLs) instead of defaults",
    )
    args = parser.parse_args(argv)

    if args.command == "list":
        print("\n".join(SAMPLES))
        return 0
    names = list(SAMPLES) if args.name == "all" else [args.name]
    unknown = [n for n in names if n not in SAMPLES]
    if unknown:
        print(f"unknown email {unknown[0]!r}; one of: {', '.join(SAMPLES)}", file=sys.stderr)
        return 2
    out = Path(args.out)
    for path in preview(names, out, args.env):
        print(path)
    if len(names) > 1:
        print(_write_index(out, names))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
