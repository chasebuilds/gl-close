"""Command line: gl-close entries | calendar | tieout | flux | status | demo."""

from __future__ import annotations

import argparse
import shutil
import sys
from importlib import resources
from pathlib import Path

from . import __version__
from .engine import CloseRun, run_close
from .html_report import render_html
from .loaders import load_config
from .report import SECTIONS, full_json, full_markdown, headline, render

FORMATS = ("text", "csv", "json", "md", "html")


def demo_dir() -> Path:
    return Path(str(resources.files("gl_close") / "demo_data"))


def emit(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {out}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def section_output(run: CloseRun, section: str, fmt: str) -> str:
    return render_html(run) if fmt == "html" else render(run, section, fmt)


def write_bundle(run: CloseRun, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "entries.csv": render(run, "entries", "csv"),
        "calendar.csv": render(run, "calendar", "csv"),
        "flux.csv": render(run, "flux", "csv"),
        "status.csv": render(run, "status", "csv"),
        "tieout.txt": render(run, "tieout", "text"),
        "report.md": full_markdown(run),
        "report.json": full_json(run),
        "report.html": render_html(run),
    }
    paths = []
    for name, text in files.items():
        p = out / name
        p.write_text(text, encoding="utf-8", newline="\n")
        paths.append(p)
    return paths


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="gl-close", description="Month-end close checklist and accrual engine.")
    ap.add_argument("--version", action="version", version=f"gl-close {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    helps = {
        "entries": "generate accrual, reversal, prepaid and deferred revenue journal entries",
        "calendar": "close calendar: critical path, slack, late tasks, owner overload",
        "tieout": "run tie-out checks (exit 1 if any fail)",
        "flux": "period-over-period flux analysis",
        "status": "task status progress view",
    }
    for name, h in helps.items():
        p = sub.add_parser(name, help=h, description=h)
        p.add_argument("--config", "-c", required=True, help="close package TOML file")
        p.add_argument("--period", help="override the period in the TOML (YYYY-MM)")
        p.add_argument("--format", "-f", choices=FORMATS, default="text", help="html renders the full report")
        p.add_argument("--output", "-o", help="write to this file instead of stdout")
    d = sub.add_parser("demo", help="run the full close on the bundled synthetic company",
                       description="Run every section on the bundled synthetic data.")
    d.add_argument("--out", help="write inputs and all outputs (CSV, JSON, Markdown, HTML) to this folder")
    d.add_argument("--format", "-f", choices=FORMATS, default="text", help="stdout format when --out is not given")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            run = run_close(load_config(demo_dir() / "close.toml"))
            if args.out:
                out = Path(args.out)
                shutil.copytree(demo_dir(), out / "inputs", dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("__pycache__", "*.py*"))
                for p in write_bundle(run, out):
                    print(f"wrote {p}")
                return 0
            if args.format == "text":
                for s in SECTIONS:
                    print("\n".join(headline(run, s)))
                return 0
            if args.format == "csv":  # CSV has one table per file; stdout gets the JE import
                emit(render(run, "entries", "csv"), None)
            else:
                emit({"json": full_json, "md": full_markdown, "html": render_html}[args.format](run), None)
            return 0
        run = run_close(load_config(args.config, args.period))
    except (ValueError, OSError) as exc:
        print(f"gl-close: error: {exc}", file=sys.stderr)
        return 2
    emit(section_output(run, args.cmd, args.format), args.output)
    if args.cmd == "tieout" and run.tieouts.passed < len(run.tieouts.results):
        return 1
    if args.cmd == "calendar" and run.plan is None:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
