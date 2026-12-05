import csv
import io
import json
import re

import pytest

from gl_close.cli import main
from gl_close.engine import run_close
from gl_close.html_report import render_html


@pytest.mark.parametrize("cmd", ["entries", "calendar", "flux", "status"])
@pytest.mark.parametrize("fmt", ["text", "csv", "json", "md"])
def test_section_commands_all_formats(cmd, fmt, demo_path, capsys):
    assert main([cmd, "-c", str(demo_path), "-f", fmt]) == 0
    out = capsys.readouterr().out
    assert out.strip()
    if fmt == "json":
        json.loads(out)
    if fmt == "csv":
        assert list(csv.reader(io.StringIO(out)))[0]


def test_tieout_exit_code_reflects_failures(demo_path, capsys):
    assert main(["tieout", "-c", str(demo_path)]) == 1
    assert "3 of 6 passed" in capsys.readouterr().out


def test_entries_csv_columns_and_balance(demo_path, capsys):
    main(["entries", "-c", str(demo_path), "-f", "csv"])
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert list(rows[0]) == ["entry_id", "date", "account", "debit", "credit", "memo", "source_rule", "reverses"]
    by_entry = {}
    for r in rows:
        by_entry.setdefault(r["entry_id"], 0)
        by_entry[r["entry_id"]] += float(r["debit"]) * 100 - float(r["credit"]) * 100
    assert len(by_entry) == 13 and all(round(v) == 0 for v in by_entry.values())


def test_output_file(tmp_path, demo_path):
    out = tmp_path / "cal.md"
    assert main(["calendar", "-c", str(demo_path), "-f", "md", "-o", str(out)]) == 0
    assert "| id |" in out.read_text(encoding="utf-8")


def test_html_format_on_section(demo_path, capsys):
    main(["flux", "-c", str(demo_path), "-f", "html"])
    assert capsys.readouterr().out.startswith("<!doctype html>")


def test_missing_config_exit_2(tmp_path, capsys):
    assert main(["entries", "-c", str(tmp_path / "nope.toml")]) == 2
    assert "error" in capsys.readouterr().err


def test_calendar_cycle_exit_1(tmp_path, demo_path, capsys):
    import shutil
    d = tmp_path / "pkg"
    shutil.copytree(demo_path.parent, d)
    text = (d / "tasks.csv").read_text(encoding="utf-8").replace("T01,AP cutoff and subledger close,Dana,4,1,",
                                                                  "T01,AP cutoff and subledger close,Dana,4,1,T14")
    (d / "tasks.csv").write_text(text, encoding="utf-8")
    assert main(["calendar", "-c", str(d / "close.toml")]) == 1
    assert "dependency cycle" in capsys.readouterr().out


def test_demo_summary(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "13 journal entries" in out and "T01 -> T05 -> T10" in out and "3 of 6 passed" in out


def test_demo_out_writes_bundle(tmp_path):
    assert main(["demo", "--out", str(tmp_path / "o")]) == 0
    names = {p.name for p in (tmp_path / "o").iterdir()}
    assert {"entries.csv", "calendar.csv", "report.html", "report.md", "report.json", "inputs"} <= names
    assert (tmp_path / "o" / "inputs" / "close.toml").exists()
    json.loads((tmp_path / "o" / "report.json").read_text(encoding="utf-8"))


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "gl-close" in capsys.readouterr().out


def test_html_self_contained_and_complete(demo_cfg):
    html = render_html(run_close(demo_cfg))
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html)
    assert "@import" not in html and "url(" not in html
    assert "<svg" in html and 'class="g-bar crit' in html and "g-deadline" in html
    assert "prefers-reduced-motion" in html and 'data-theme="dark"' in html and "prefers-color-scheme:dark" in html
    for view in ("overview", "calendar", "tieouts", "entries", "flux", "status"):
        assert f'id="v-{view}"' in html


def test_html_escapes_user_text(demo_cfg):
    demo_cfg.company = "<script>alert(1)</script> & Co"
    html = render_html(run_close(demo_cfg))
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html


@pytest.mark.parametrize("fmt, start", [("csv", "entry_id,"), ("json", "{"), ("md", "# Close report"), ("html", "<!doctype")])
def test_demo_stdout_formats(fmt, start, capsys):
    assert main(["demo", "-f", fmt]) == 0
    assert capsys.readouterr().out.startswith(start)
