"""Text, CSV, JSON and Markdown renderers for each close section."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from dataclasses import asdict, is_dataclass
from decimal import Decimal

from .engine import CloseRun
from .entries import JE_FIELDS, je_rows, summarize
from .money import fmt

SECTIONS = ("entries", "calendar", "tieout", "flux", "status")


def _plain(v: object) -> object:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (dt.date,)):
        return v.isoformat()
    if is_dataclass(v) and not isinstance(v, type):
        return _plain(asdict(v))
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_plain(x) for x in v]
    return v


def _cell(v: object) -> str:
    if isinstance(v, Decimal):
        return fmt(v) if v.as_tuple().exponent == -2 else str(v)
    if isinstance(v, bool):
        return "ok" if v else "FAIL"
    return "" if v is None else str(v)


# ---------- section data as (headers, rows) ----------

def entries_table(run: CloseRun) -> tuple[list[str], list[list[object]]]:
    rows = je_rows(run.entries)
    return JE_FIELDS, [[r[k] for k in JE_FIELDS] for r in rows]


def calendar_table(run: CloseRun) -> tuple[list[str], list[list[object]]]:
    h = ["id", "name", "owner", "hours", "es_h", "ef_h", "slack_h", "start_bd", "finish_bd",
         "start_date", "finish_date", "due_bd", "critical", "late"]
    if not run.plan:
        return h, []
    rows = [[tp.task.id, tp.task.name, tp.task.owner, tp.task.hours, tp.es, tp.ef, tp.slack, tp.start_bd,
             tp.finish_bd, tp.start_date, tp.finish_date, tp.task.due_bd or "", "yes" if tp.critical else "",
             ",".join(x for x, f in (("deadline", tp.late_deadline), ("due", tp.late_due)) if f)]
            for tp in run.plan.tasks]
    return h, rows


def tieout_table(run: CloseRun) -> tuple[list[str], list[list[object]]]:
    return ["check", "name", "result", "summary"], [
        [r.id, r.name, "PASS" if r.passed else "FAIL", r.summary] for r in run.tieouts.results]


def flux_table(run: CloseRun) -> tuple[list[str], list[list[object]]]:
    h = ["account", "name", "basis", "current", "prior", "variance", "pct", "flagged", "explanation"]
    return h, [[i.account, i.name, i.basis, i.current, i.prior, i.variance, "" if i.pct is None else f"{i.pct}%",
                 "needs explanation" if i.needs_explanation else ("explained" if i.flagged else ""), i.explanation]
               for i in run.tieouts.flux_items]


def status_table(run: CloseRun) -> tuple[list[str], list[list[object]]]:
    h = ["id", "name", "owner", "hours", "status", "finish_bd", "critical", "note", "warnings"]
    return h, [[r.task.id, r.task.name, r.task.owner, r.task.hours, r.status.replace("_", " "), r.finish_bd or "",
                "yes" if r.critical else "", r.note, "; ".join(r.warnings)] for r in run.progress.rows]


TABLES = {"entries": entries_table, "calendar": calendar_table, "tieout": tieout_table,
          "flux": flux_table, "status": status_table}


# ---------- generic formatters ----------

def text_table(headers: list[str], rows: list[list[object]]) -> str:
    cells = [[_cell(c) for c in r] for r in rows]
    widths = [max([len(h)] + [len(r[i]) for r in cells]) for i, h in enumerate(headers)]
    numeric = [all(isinstance(r[i], (Decimal, int)) and not isinstance(r[i], bool) for r in rows if r[i] != "")
               and bool(rows) for i in range(len(headers))]

    def line(vals: list[str]) -> str:
        return "  ".join(v.rjust(w) if n else v.ljust(w) for v, w, n in zip(vals, widths, numeric, strict=True)).rstrip()

    return "\n".join([line(headers), line(["-" * w for w in widths])] + [line(r) for r in cells])


def md_table(headers: list[str], rows: list[list[object]]) -> str:
    def esc(s: str) -> str:
        return s.replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(esc(_cell(c)) for c in r) + " |" for r in rows]
    return "\n".join(out)


def csv_text(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(headers)
    w.writerows([[str(c) if isinstance(c, Decimal) else ("" if c is None else c) for c in r] for r in rows])
    return buf.getvalue()


# ---------- section headlines ----------

def headline(run: CloseRun, section: str) -> list[str]:
    cfg = run.cfg
    if section == "entries":
        out = [f"{len(run.entries)} journal entries for {cfg.period}, all balanced: "
               f"{all(je.balanced for je in run.entries)}"]
        out += [f"  {s['kind']:<9} {s['entries']:>3} entries  {fmt(s['total']):>14}" for s in summarize(run.entries)]
        return out
    if section == "calendar":
        if not run.plan:
            return ["Close calendar cannot be built:"] + [f"  - {i}" for i in run.plan_issues]
        p = run.plan
        out = [f"Critical path: {' -> '.join(p.critical_path)} ({p.length_hours} h, {p.length_bd} business days)",
               f"Deadline BD{p.deadline_bd} = {p.deadline_date}; capacity {p.capacity} h per owner per day"]
        out += [f"  LATE {tp.task.id} {tp.task.name}: finishes BD{tp.finish_bd} ({tp.finish_date})"
                + (f", due BD{tp.task.due_bd}" if tp.late_due else "") for tp in p.late]
        out += [f"  OVERLOAD {o.owner} on BD{o.bd} ({o.date}): {o.hours} h across {', '.join(o.tasks)}"
                for o in p.overloads]
        return out
    if section == "tieout":
        t = run.tieouts
        return [f"Tie-outs for {cfg.period}: {t.passed} of {len(t.results)} passed"]
    if section == "flux":
        items = run.tieouts.flux_items
        flagged = [i for i in items if i.flagged]
        return [f"Flux {cfg.period} vs {cfg.period.prev}: {len(flagged)} accounts over "
                f"${fmt(cfg.flux_abs)} {cfg.flux_rule} {cfg.flux_pct}%, "
                f"{sum(i.needs_explanation for i in flagged)} need an explanation"]
    if section == "status":
        pr = run.progress
        bar = "#" * int(pr.pct_hours / 5) + "." * (20 - int(pr.pct_hours / 5))
        out = [f"Progress [{bar}] {pr.pct_hours}% of {pr.hours_total} h done",
               "  " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in pr.counts.items())]
        out += [f"  WARN {w}" for w in pr.warnings]
        out += [f"  WARN status file names unknown task {u}" for u in pr.unknown_ids]
        return out
    raise ValueError(section)


def render(run: CloseRun, section: str, fmt_name: str) -> str:
    headers, rows = TABLES[section](run)
    if fmt_name == "csv":
        return csv_text(headers, rows)
    if fmt_name == "json":
        return json.dumps(_plain(section_json(run, section)), indent=2) + "\n"
    if fmt_name == "md":
        return "\n".join([f"## {section.title()}", ""] + [f"- {h.strip()}" for h in headline(run, section)]
                         + ["", md_table(headers, rows), ""])
    if fmt_name == "text":
        return "\n".join(headline(run, section) + ["", text_table(headers, rows), ""])
    raise ValueError(f"unknown format {fmt_name}")


def section_json(run: CloseRun, section: str) -> object:
    if section == "entries":
        return {"summary": summarize(run.entries), "entries": [
            {"entry_id": je.entry_id, "date": je.date, "source_rule": je.source_rule, "memo": je.memo,
             "reverses": je.reverses, "balanced": je.balanced, "lines": je.lines} for je in run.entries]}
    if section == "calendar":
        if not run.plan:
            return {"issues": run.plan_issues}
        p = run.plan
        return {"critical_path": p.critical_path, "length_hours": p.length_hours, "length_bd": p.length_bd,
                "deadline_bd": p.deadline_bd, "deadline_date": p.deadline_date, "overloads": p.overloads,
                "tasks": [{"id": tp.task.id, "name": tp.task.name, "owner": tp.task.owner, "hours": tp.task.hours,
                           "depends": tp.task.depends, "es": tp.es, "ef": tp.ef, "ls": tp.ls, "lf": tp.lf,
                           "slack": tp.slack, "critical": tp.critical, "start_bd": tp.start_bd,
                           "finish_bd": tp.finish_bd, "start_date": tp.start_date, "finish_date": tp.finish_date,
                           "due_bd": tp.task.due_bd, "late_deadline": tp.late_deadline, "late_due": tp.late_due}
                          for tp in p.tasks]}
    if section == "tieout":
        return {"passed": run.tieouts.passed, "total": len(run.tieouts.results), "results": run.tieouts.results}
    if section == "flux":
        return [dict(asdict(i), needs_explanation=i.needs_explanation) for i in run.tieouts.flux_items]
    if section == "status":
        pr = run.progress
        return {"pct_hours": pr.pct_hours, "hours_total": pr.hours_total, "hours_done": pr.hours_done,
                "counts": pr.counts, "warnings": pr.warnings, "unknown_ids": pr.unknown_ids,
                "rows": [{"id": r.task.id, "status": r.status, "note": r.note, "finish_bd": r.finish_bd,
                          "critical": r.critical, "warnings": r.warnings} for r in pr.rows]}
    raise ValueError(section)


def full_json(run: CloseRun) -> str:
    doc = {"company": run.cfg.company, "period": str(run.cfg.period)}
    doc.update({s: section_json(run, s) for s in SECTIONS})
    return json.dumps(_plain(doc), indent=2) + "\n"


def full_markdown(run: CloseRun) -> str:
    head = [f"# Close report: {run.cfg.company}, {run.cfg.period}", "",
            "Generated by gl-close. Synthetic or user-supplied data; not accounting advice.", ""]
    return "\n".join(head + [render(run, s, "md") for s in SECTIONS])
