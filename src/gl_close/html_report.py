"""Self-contained glass HTML report: no external fonts, scripts, styles or images."""

from __future__ import annotations

import json
from decimal import Decimal
from html import escape

from .closeplan import Plan
from .engine import CloseRun
from .entries import summarize
from .money import fmt


def e(v: object) -> str:
    return escape("" if v is None else str(v), quote=True)


def money_cell(d: Decimal) -> str:
    return f'<td class="n num">{fmt(d)}</td>'


def pill(ok: bool, yes: str = "pass", no: str = "fail") -> str:
    return f'<span class="pill {"good" if ok else "bad"}">{e(yes if ok else no)}</span>'


def gantt_svg(plan: Plan, compact: bool = False) -> str:
    cap = plan.capacity
    days = max(plan.deadline_bd, plan.length_bd, 1)
    label_w, width, row_h, top = (0 if compact else 270), 1040, (16 if compact else 30), 44
    day_w = (width - label_w - 12) / days
    height = top + row_h * len(plan.tasks) + 14

    def x(h: Decimal) -> float:
        return label_w + float(h / cap) * day_w

    out = [f'<svg class="gantt" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="Close calendar Gantt chart, critical path highlighted">']
    for d in range(days + 1):
        gx = label_w + d * day_w
        out.append(f'<line class="g-grid" x1="{gx:.1f}" y1="{top - 8}" x2="{gx:.1f}" y2="{height - 6}"/>')
    by_bd = {tp.start_bd: tp.start_date for tp in plan.tasks} | {tp.finish_bd: tp.finish_date for tp in plan.tasks}
    for d in range(1, days + 1):
        cx = label_w + (d - 0.5) * day_w
        date = by_bd.get(d)
        out.append(f'<text class="g-day" x="{cx:.1f}" y="16" text-anchor="middle">BD{d}</text>')
        if date and not compact:
            out.append(f'<text class="g-date" x="{cx:.1f}" y="31" text-anchor="middle">{date:%a %b} {date.day}</text>')
    dx = label_w + plan.deadline_bd * day_w
    out.append(f'<line class="g-deadline" x1="{dx:.1f}" y1="{top - 10}" x2="{dx:.1f}" y2="{height - 4}"/>')
    pos = {tp.task.id: i for i, tp in enumerate(plan.tasks)}
    crit_edges = set(zip(plan.critical_path, plan.critical_path[1:], strict=False))
    if not compact:
        for tp in plan.tasks:
            for d in tp.task.depends:
                src = plan.tasks[pos[d]]
                y1, y2 = top + pos[d] * row_h + row_h / 2, top + pos[tp.task.id] * row_h + row_h / 2
                x1, x2 = x(src.ef), x(tp.es)
                cls = "g-dep crit" if (d, tp.task.id) in crit_edges else "g-dep"
                out.append(f'<path class="{cls}" d="M{x1:.1f},{y1:.1f} C{x1 + 14:.1f},{y1:.1f} '
                           f'{x2 - 14:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"/>')
    for i, tp in enumerate(plan.tasks):
        y = top + i * row_h
        bh = row_h - (6 if compact else 12)
        cls = "g-bar" + (" crit" if tp.critical else "") + (" late" if tp.late_deadline or tp.late_due else "")
        w = max(x(tp.ef) - x(tp.es), 3)
        tip = (f"{tp.task.id} {tp.task.name} | {tp.task.owner} | {tp.task.hours} h | BD{tp.start_bd}-BD{tp.finish_bd}"
               f" | slack {tp.slack} h" + (" | critical" if tp.critical else ""))
        out.append(f'<g><title>{e(tip)}</title><rect class="{cls}" x="{x(tp.es):.1f}" y="{y + (row_h - bh) / 2:.1f}" '
                   f'width="{w:.1f}" height="{bh}" rx="{min(6, bh / 2):.0f}"/></g>')
        if not compact:
            name = tp.task.name if len(tp.task.name) <= 30 else tp.task.name[:29] + "..."
            out.append(f'<text class="g-label" x="4" y="{y + row_h / 2 + 4:.1f}"><tspan class="g-id">{e(tp.task.id)}</tspan>'
                       f' {e(name)}</text>')
            out.append(f'<text class="g-owner" x="{label_w - 8}" y="{y + row_h / 2 + 4:.1f}" text-anchor="end">'
                       f'{e(tp.task.owner)}</text>')
    out.append(f'<text class="g-dl" x="{dx + 5:.1f}" y="{height - 8}">deadline BD{plan.deadline_bd}</text>')
    out.append("</svg>")
    return "".join(out)


def table(headers: list[tuple[str, bool]], body: list[str], cls: str = "") -> str:
    th = "".join(f'<th class="{"n" if n else ""}">{e(h)}</th>' for h, n in headers)
    return f'<div class="scroll {cls}"><table><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def build_views(run: CloseRun) -> dict[str, str]:
    cfg, t, plan, pr = run.cfg, run.tieouts, run.plan, run.progress
    flagged = [i for i in t.flux_items if i.flagged]
    unexplained = [i for i in flagged if i.needs_explanation]
    sums = summarize(run.entries)
    je_total = sum((s["total"] for s in sums), Decimal(0))
    failed = [r for r in t.results if not r.passed]

    attention = [f'<li><span class="pill bad">tie-out</span> {e(r.name)}: {e(r.summary)}</li>' for r in failed]
    if plan:
        attention += [f'<li><span class="pill warn">late</span> {e(tp.task.id)} {e(tp.task.name)} finishes '
                      f'BD{tp.finish_bd} ({tp.finish_date:%b} {tp.finish_date.day}), deadline BD{plan.deadline_bd}</li>'
                      for tp in plan.late]
        attention += [f'<li><span class="pill warn">overload</span> {e(o.owner)} has {o.hours} h on BD{o.bd} '
                      f'({", ".join(o.tasks)}), capacity {plan.capacity} h</li>' for o in plan.overloads]
    else:
        attention += [f'<li><span class="pill bad">calendar</span> {e(i)}</li>' for i in run.plan_issues]
    attention += [f'<li><span class="pill flat">status</span> {e(w)}</li>' for w in pr.warnings]

    tiles = f"""<div class="tiles">
  <div class="card lift tile"><span class="lbl">Journal entries {info("je")}</span><span class="big num">{len(run.entries)}</span>
    <span class="note num">${fmt(je_total)} total debits</span></div>
  <div class="card lift tile solid"><span class="lbl">Critical path {info("cp")}</span>
    <span class="big num">{(plan.length_bd if plan else "n/a")}<small> BD</small></span>
    <span class="note">{(f"{plan.length_hours} h, deadline BD{plan.deadline_bd}" if plan else "calendar has errors")}</span></div>
  <div class="card lift tile"><span class="lbl">Tie-outs passed {info("tie")}</span>
    <span class="big num">{t.passed}<small>/{len(t.results)}</small></span>{pill(not failed, "all clear", f"{len(failed)} failing")}</div>
  <div class="card lift tile"><span class="lbl">Close progress {info("prog")}</span><span class="big num">{pr.pct_hours}<small>%</small></span>
    <span class="note">{pr.counts["done"]} of {len(pr.rows)} tasks done, {pr.counts["blocked"]} blocked</span></div>
</div>"""
    tie_list = "".join(f'<li>{pill(r.passed)} <b>{e(r.name)}</b><span class="sum">{e(r.summary)}</span></li>'
                       for r in t.results)
    overview = f"""<div class="head"><div><h1>{e(cfg.company)}: {cfg.period.end:%B %Y} close</h1>
  <p class="sub">Accruals, reversals, prepaid amortization and deferred revenue entries for {cfg.period}, a close calendar
  with its critical path, and the tie-outs that say whether the books are ready to sign.</p></div>
  <span class="tag">period {cfg.period}</span></div>
{tiles}
<div class="grid2">
  <section class="card panel-card solid-read"><h2>Tie-outs {info("tie")}</h2><ul class="checks">{tie_list}</ul></section>
  <section class="card panel-card solid-read"><h2>Needs attention</h2>
    {"<ul class='att'>" + "".join(attention) + "</ul>" if attention else "<p>Nothing open.</p>"}</section>
</div>
{f'<section class="card panel-card"><div class="row-head"><h2>Close calendar at a glance {info("cp")}</h2>{legend()}</div>{gantt_svg(plan, compact=True)}</section>' if plan else ""}"""

    if plan:
        cal_rows = [f'<tr class="{"crit" if tp.critical else ""}"><td class="num">{e(tp.task.id)}</td><td>{e(tp.task.name)}</td>'
                    f'<td>{e(tp.task.owner)}</td><td class="n num">{tp.task.hours}</td><td class="n num">BD{tp.start_bd}</td>'
                    f'<td class="n num">BD{tp.finish_bd}</td><td class="n num">{tp.finish_date:%b} {tp.finish_date.day}</td>'
                    f'<td class="n num">{tp.slack}</td><td>{"BD" + str(tp.task.due_bd) if tp.task.due_bd else ""}</td>'
                    f'<td>{pill(False, "", "late") if tp.late_deadline or tp.late_due else ""}'
                    f'{CRIT if tp.critical else ""}</td></tr>' for tp in plan.tasks]
        over = "".join(f"<li>{e(o.owner)}: {o.hours} h on BD{o.bd} ({o.date:%b} {o.date.day}) across {e(', '.join(o.tasks))}</li>"
                       for o in plan.overloads) or "<li>No owner is over capacity.</li>"
        calendar = f"""<div class="head"><div><h1>Close calendar</h1>
  <p class="sub">Each bar starts as soon as its dependencies finish. BD1 is the first business day after {cfg.period.end:%B} {cfg.period.end.day};
  weekends and {len(cfg.holidays)} listed holidays are skipped. Critical path: {e(" -> ".join(plan.critical_path))}.</p></div>
  <span class="tag">{plan.length_hours} h on the critical path</span></div>
<section class="card panel-card"><div class="row-head"><h2>Gantt {info("gantt")}</h2>{legend()}</div>{gantt_svg(plan)}</section>
<div class="grid2">
  <section class="card panel-card solid-read"><h2>Owner overload {info("load")}</h2><ul class="att">{over}</ul></section>
  <section class="card panel-card solid-read"><h2>Deadline</h2><p>Close deadline is BD{plan.deadline_bd},
  {plan.deadline_date:%A %B} {plan.deadline_date.day}. {len(plan.late)} task(s) finish late.</p></section>
</div>
<section class="card panel-card solid-read"><h2>Schedule</h2>{table([("Task", False), ("Name", False), ("Owner", False), ("Hours", True), ("Start", True), ("Finish", True), ("Date", True), ("Slack h", True), ("Due", False), ("Flags", False)], cal_rows)}</section>"""
    else:
        calendar = ('<div class="head"><div><h1>Close calendar</h1><p class="sub">The task list has errors, so no schedule was built.</p>'
                    '</div></div><section class="card panel-card solid-read"><ul class="att">'
                    + "".join(f"<li>{e(i)}</li>" for i in run.plan_issues) + "</ul></section>")

    tie_cards = []
    for r in t.results:
        detail = ""
        if r.rows:
            keys = [k for k in r.rows[0] if k != "ok"]
            body = []
            for row in r.rows:
                cells = "".join(money_cell(v) if isinstance(v, Decimal) and v.as_tuple().exponent == -2
                                else f"<td>{e(v)}</td>" for v in (row[k] for k in keys))
                body.append(f'<tr>{cells}<td>{pill(bool(row.get("ok")), "ok", "off")}</td></tr>')
            detail = table([(k.replace("_", " "), isinstance(r.rows[0][k], Decimal)) for k in keys] + [("", False)], body)
        tie_cards.append(f'<section class="card panel-card solid-read"><div class="row-head"><h2>{e(r.name)} '
                         f'{info(r.id)}</h2>{pill(r.passed)}</div><p>{e(r.summary)}</p>{detail}</section>')
    tieouts = (f'<div class="head"><div><h1>Tie-outs</h1><p class="sub">Run on the {cfg.period} trial balance after this '
               f'period\'s generated entries are applied.</p></div><span class="tag">{t.passed} of {len(t.results)} pass</span></div>'
               + "".join(tie_cards))

    je_rows = []
    for je in run.entries:
        for i, ln in enumerate(je.lines):
            je_rows.append(f'<tr><td class="num">{e(je.entry_id) if i == 0 else ""}</td><td class="num">{je.date if i == 0 else ""}</td>'
                           f'<td class="num">{e(ln.account)} <span class="dim">{e(cfg.accounts[ln.account].name)}</span></td>'
                           f'<td class="n num">{fmt(ln.debit) if ln.debit else ""}</td><td class="n num">{fmt(ln.credit) if ln.credit else ""}</td>'
                           f'<td>{e(je.source_rule) if i == 0 else ""}</td></tr>')
    sum_rows = [f'<tr><td>{e(s["kind"])}</td><td class="n num">{s["entries"]}</td>{money_cell(s["total"])}</tr>' for s in sums]
    entries = f"""<div class="head"><div><h1>Journal entries</h1><p class="sub">Every entry balances. Accruals post on
  {cfg.period.end}; their reversals post on {cfg.period.next.start}. Schedules round to cents and the last month takes the residue.</p></div>
  <span class="tag">{len(run.entries)} entries</span></div>
<div class="grid2"><section class="card panel-card solid-read"><h2>Summary</h2>{table([("Kind", False), ("Entries", True), ("Debits", True)], sum_rows)}</section>
<section class="card panel-card"><h2>Export</h2><p>Run <code>gl-close entries --config close.toml --format csv</code> for the import file:
entry id, date, account, debit, credit, memo, source rule and the entry it reverses.</p></section></div>
<section class="card panel-card solid-read"><h2>Lines</h2>{table([("Entry", False), ("Date", False), ("Account", False), ("Debit", True), ("Credit", True), ("Rule", False)], je_rows)}</section>"""

    flux_rows = [f'<tr><td class="num">{e(i.account)}</td><td>{e(i.name)}</td><td>{e(i.basis)}</td>{money_cell(i.current)}{money_cell(i.prior)}'
                 f'{money_cell(i.variance)}<td class="n num">{"new" if i.pct is None else f"{i.pct}%"}</td>'
                 f'<td>{pill(False, "", "explain") if i.needs_explanation else (pill(True, "explained") if i.flagged else "")}</td>'
                 f'<td>{e(i.explanation)}</td></tr>' for i in t.flux_items]
    flux = f"""<div class="head"><div><h1>Flux analysis</h1><p class="sub">{cfg.period} vs {cfg.period.prev}. Flagged when the
  variance is at least ${fmt(cfg.flux_abs)} {cfg.flux_rule} {cfg.flux_pct}%. Balance sheet accounts compare balances; P&amp;L accounts compare the month's activity.</p></div>
  <span class="tag">{len(flagged)} flagged, {len(unexplained)} unexplained</span></div>
<section class="card panel-card solid-read">{table([("Account", False), ("Name", False), ("Basis", False), ("Current", True), ("Prior", True), ("Variance", True), ("%", True), ("", False), ("Explanation", False)], flux_rows)}</section>"""

    st_rows = [f'<tr><td class="num">{e(r.task.id)}</td><td>{e(r.task.name)}</td><td>{e(r.task.owner)}</td>'
               f'<td><span class="pill st-{r.status}">{e(r.status.replace("_", " "))}</span></td><td class="n num">{r.task.hours}</td>'
               f'<td>{e(r.note)}{"<br><span class=dimwarn>" + e("; ".join(r.warnings)) + "</span>" if r.warnings else ""}</td></tr>'
               for r in pr.rows]
    seg = "".join(f'<i class="seg st-{k}" style="flex:{v}" title="{e(k.replace("_", " "))}: {v}"></i>' for k, v in pr.counts.items() if v)
    status = f"""<div class="head"><div><h1>Close status</h1><p class="sub">{pr.hours_done} of {pr.hours_total} planned hours are done.</p></div>
  <span class="tag">{pr.pct_hours}% by hours</span></div>
<section class="card panel-card"><div class="segbar">{seg}</div><div class="legend" style="margin-top:10px">
{"".join(f'<span><i class="sw st-{k}"></i>{e(k.replace("_", " "))} {v}</span>' for k, v in pr.counts.items())}</div></section>
<section class="card panel-card solid-read">{table([("Task", False), ("Name", False), ("Owner", False), ("Status", False), ("Hours", True), ("Note", False)], st_rows)}</section>"""

    return {"overview": overview, "calendar": calendar, "tieouts": tieouts, "entries": entries, "flux": flux, "status": status}


CRIT = ' <span class="pill crit">critical</span>'


def info(key: str) -> str:
    return f'<span class="i" data-tip="{e(key)}" tabindex="0" aria-label="What does this mean?">?</span>'


def legend() -> str:
    return ('<div class="legend"><span><i class="sw" style="--c:var(--me)"></i>Critical</span>'
            '<span><i class="sw" style="--c:var(--ink-3)"></i>Has slack</span>'
            '<span><i class="sw late-sw"></i>Late</span><span><i class="tk dl"></i>Deadline</span></div>')


TIPS = {
    "je": "<span class='t'>Journal entries</span>Accruals, their day-1 reversals, prepaid amortization and deferred revenue releases. Each one has equal debits and credits.",
    "cp": "<span class='t'>Critical path</span>The longest chain of dependent tasks. Any delay on it delays the whole close.",
    "tie": "<span class='t'>Tie-outs</span>Checks that the numbers agree with each other: TB balances, roll-forward, subledgers, reversals, schedules, flux.",
    "prog": "<span class='t'>Progress</span>Share of planned task hours marked done in the status file.",
    "gantt": "<span class='t'>Gantt</span>One bar per task across close business days. Coral bars have zero slack. Hover a bar for detail.",
    "load": "<span class='t'>Overload</span>Hours one owner is scheduled for on one day, above the daily capacity. The schedule does not level this; move work or add help.",
    "tb_balanced": "<span class='t'>TB balances</span>Total debits equal total credits.",
    "rollforward": "<span class='t'>Roll-forward</span>Opening balance plus the month's activity equals the closing balance, per balance sheet account.",
    "subledger": "<span class='t'>Subledger</span>AP, AR and fixed asset subledger totals agree with the GL control accounts within tolerance.",
    "reversals": "<span class='t'>Reversals</span>Every accrual from last month was reversed on day 1 of this month with mirrored lines.",
    "schedules": "<span class='t'>Schedules</span>Prepaid and deferred revenue balances equal what the schedules say is still unrecognized.",
    "flux": "<span class='t'>Flux</span>Accounts that moved more than the $ and % thresholds need a written explanation.",
}

CSS = """
:root{--wall:#cdb9a3;--wall-2:#e9ddcf;--wood:#6b4a33;--wood-2:#8a6447;--floor:#b89a80;--glow:#fff6e6;--leaf:#6f7f52;--sofa-1:#4a3a30;--sofa-2:#2c221c;--paper:#fbf6ee;
--ink:#2a2019;--ink-2:rgba(42,32,25,.66);--ink-3:rgba(42,32,25,.40);--glass:rgba(255,250,244,.20);--glass-edge:rgba(255,255,255,.55);--card:rgba(255,252,248,.52);--card-hi:rgba(255,255,255,.78);--solidcard:rgba(255,252,248,.86);
--shadow:rgba(70,40,20,.22);--me:#d94f31;--good:#1a8a65;--good-bg:rgba(31,154,114,.14);--bad:#bf3f27;--bad-bg:rgba(226,88,58,.14);--warn:#9a5d0b;--warn-bg:rgba(200,130,20,.15);
--solid:#2a2019;--solid-fg:#fbf5ee;--st-done:#1f9a72;--st-prog:#d99a2b;--st-block:#c8452c;--st-not:rgba(42,32,25,.22);
--f-ui:"Onest","Segoe UI",system-ui,sans-serif;--f-num:"Geist Mono",ui-monospace,"Cascadia Mono",Consolas,monospace;--r-lg:28px;--r-md:18px;--r-pill:999px}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--wall:#2a1f19;--wall-2:#3b2c22;--wood:#1d140e;--wood-2:#33241a;--floor:#241a14;--glow:#ffb867;--leaf:#2f3a24;--paper:#3a2c22;
--ink:#f6ece2;--ink-2:rgba(246,236,226,.70);--ink-3:rgba(246,236,226,.40);--glass:rgba(34,24,18,.32);--glass-edge:rgba(255,255,255,.14);--card:rgba(48,36,28,.55);--card-hi:rgba(70,54,42,.75);--solidcard:rgba(40,30,23,.90);
--shadow:rgba(0,0,0,.45);--me:#ff7a55;--good:#4fd1a1;--good-bg:rgba(79,209,161,.14);--bad:#ff8a6a;--bad-bg:rgba(255,122,85,.16);--warn:#f0b45a;--warn-bg:rgba(240,180,90,.15);
--solid:#f6ece2;--solid-fg:#2a2019;--st-not:rgba(246,236,226,.22);color-scheme:dark}}
:root[data-theme="dark"]{--wall:#2a1f19;--wall-2:#3b2c22;--wood:#1d140e;--wood-2:#33241a;--floor:#241a14;--glow:#ffb867;--leaf:#2f3a24;--paper:#3a2c22;
--ink:#f6ece2;--ink-2:rgba(246,236,226,.70);--ink-3:rgba(246,236,226,.40);--glass:rgba(34,24,18,.32);--glass-edge:rgba(255,255,255,.14);--card:rgba(48,36,28,.55);--card-hi:rgba(70,54,42,.75);--solidcard:rgba(40,30,23,.90);
--shadow:rgba(0,0,0,.45);--me:#ff7a55;--good:#4fd1a1;--good-bg:rgba(79,209,161,.14);--bad:#ff8a6a;--bad-bg:rgba(255,122,85,.16);--warn:#f0b45a;--warn-bg:rgba(240,180,90,.15);
--solid:#f6ece2;--solid-fg:#2a2019;--st-not:rgba(246,236,226,.22);color-scheme:dark}
*{box-sizing:border-box}html,body{min-height:100%;margin:0}
body{background:var(--wall);color:var(--ink);font-family:var(--f-ui);font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased}
.num{font-family:var(--f-num);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
code{font-family:var(--f-num);font-size:12px;background:var(--card);padding:1px 5px;border-radius:6px}
.room{position:fixed;inset:0;z-index:0;overflow:hidden;background:radial-gradient(60% 50% at 78% 18%,var(--glow),transparent 70%),linear-gradient(180deg,var(--wall-2) 0%,var(--wall) 62%,var(--floor) 62.2%,var(--floor) 100%)}
.room i{position:absolute;display:block}
.room .panel{left:0;top:0;width:13%;height:70%;background:repeating-linear-gradient(90deg,var(--wood) 0 18px,var(--wood-2) 18px 22px)}
.room .shelf{right:6%;top:8%;width:30%;height:46%;border-radius:6px;background:linear-gradient(180deg,var(--wood-2),var(--wood));box-shadow:inset 0 -14px 0 rgba(0,0,0,.18)}
.room .window{right:9%;top:11%;width:24%;height:34%;border-radius:4px;background:linear-gradient(160deg,var(--glow),var(--wall-2));opacity:.9}
.room .wallcal{left:17%;top:9%;width:15%;height:30%;border-radius:6px;background:linear-gradient(var(--wood-2),var(--wood-2)) top/100% 18% no-repeat,repeating-linear-gradient(90deg,transparent 0 13%,rgba(0,0,0,.10) 13% 14.3%),repeating-linear-gradient(180deg,transparent 0 15%,rgba(0,0,0,.10) 15% 16.5%),var(--paper);box-shadow:0 14px 30px -12px var(--shadow)}
.room .wallcal::after{content:"";position:absolute;left:58%;top:52%;width:12%;height:12%;border:3px solid var(--me);border-radius:50%;opacity:.7}
.room .sofa{left:-4%;bottom:8%;width:34%;height:22%;border-radius:40px 40px 12px 12px;background:linear-gradient(180deg,var(--sofa-1),var(--sofa-2))}
.room .lamp{left:30%;top:22%;width:160px;height:160px;border-radius:50%;background:radial-gradient(circle,var(--glow) 0%,transparent 65%)}
.room .plant{right:2%;bottom:14%;width:120px;height:240px;border-radius:60px 60px 20px 20px;background:radial-gradient(ellipse at 50% 30%,var(--leaf),transparent 70%)}
.room .table{left:40%;bottom:4%;width:26%;height:9%;border-radius:50%;background:radial-gradient(ellipse,var(--wood-2),var(--wood) 70%,transparent 72%)}
.glass{background:var(--glass);-webkit-backdrop-filter:blur(26px) saturate(150%);backdrop-filter:blur(26px) saturate(150%);border:1px solid var(--glass-edge);box-shadow:inset 0 1px 0 var(--glass-edge),0 24px 60px -20px var(--shadow)}
.card{background:var(--card);border:1px solid var(--glass-edge);border-radius:var(--r-md);box-shadow:inset 0 1px 0 var(--glass-edge);transition:transform .25s cubic-bezier(.2,.8,.2,1),background .25s}
.card.lift:hover{transform:translateY(-4px);background:var(--card-hi)}.card.solid-read{background:var(--solidcard)}
.app{position:relative;z-index:1;max-width:1180px;margin:0 auto;display:flex;flex-direction:column;gap:14px;padding:18px max(16px,env(safe-area-inset-right,0px)) 110px max(16px,env(safe-area-inset-left,0px))}
.bar{display:flex;align-items:center;gap:12px;padding:7px 8px;border-radius:var(--r-pill)}
.who{display:flex;align-items:center;gap:10px;font-weight:600;font-size:13px;white-space:nowrap}
.who b{width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:var(--solid);color:var(--solid-fg);font-size:11px;letter-spacing:.04em}
.mid{flex:1;min-width:0;display:flex;align-items:center;gap:8px;max-width:440px;margin:0 auto;padding:7px 14px;border-radius:var(--r-pill);background:var(--card);font-size:13px;color:var(--ink-2);overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.mid .orb{flex:none;width:14px;height:14px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#fff,var(--me) 55%,#3f6532)}
.chip{font-size:12px;padding:6px 12px;border-radius:var(--r-pill);background:var(--card);white-space:nowrap;color:var(--ink-2)}
.theme{font:inherit;font-size:12px;border:0;cursor:pointer;padding:6px 12px;border-radius:var(--r-pill);background:var(--solid);color:var(--solid-fg)}
.stage{border-radius:var(--r-lg);padding:clamp(18px,3vw,30px);min-height:60vh}
.head{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:6px}
h1{margin:0;font-size:clamp(24px,3.4vw,32px);font-weight:600;letter-spacing:-.025em;text-wrap:balance}
.sub{margin:4px 0 0;color:var(--ink-2);max-width:72ch}
.tag{font-family:var(--f-num);font-size:11px;padding:7px 12px;border-radius:var(--r-pill);background:var(--solid);color:var(--solid-fg);white-space:nowrap}
.view{display:flex;flex-direction:column;gap:14px}.view[hidden]{display:none}
.view.on{animation:unfrost .45s cubic-bezier(.2,.8,.2,1) both}
@keyframes unfrost{from{filter:blur(14px);opacity:.25;transform:scale(.985)}to{filter:none;opacity:1;transform:none}}
.tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.tile{padding:16px 18px;display:flex;flex-direction:column;gap:6px;min-width:0}
.tile .lbl{font-size:12px;color:var(--ink-2);display:flex;align-items:center;gap:6px}
.tile .big{font-size:30px;font-weight:500}.tile .big small{font-size:16px;opacity:.55}
.tile.solid{background:var(--solid);color:var(--solid-fg);border-color:transparent}.tile.solid .lbl,.tile.solid .note{color:inherit;opacity:.78}
.note{font-size:12px;color:var(--ink-2)}
.pill{display:inline-flex;align-items:center;gap:4px;font-size:11px;font-weight:600;padding:2px 8px;border-radius:var(--r-pill);width:fit-content;white-space:nowrap}
.pill.good{background:var(--good-bg);color:var(--good)}.pill.bad{background:var(--bad-bg);color:var(--bad)}.pill.warn{background:var(--warn-bg);color:var(--warn)}.pill.flat{background:var(--card);color:var(--ink-2)}
.pill.crit{background:var(--me);color:#fff}
.pill.st-done{background:var(--good-bg);color:var(--good)}.pill.st-in_progress{background:var(--warn-bg);color:var(--warn)}.pill.st-blocked{background:var(--bad-bg);color:var(--bad)}.pill.st-not_started{background:var(--card);color:var(--ink-2)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px}
.panel-card{padding:18px 20px;min-width:0}
.panel-card h2{margin:0 0 8px;font-size:15px;font-weight:600;display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.panel-card p{margin:0 0 10px;max-width:76ch}.panel-card p:last-child{margin-bottom:0}
.row-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}.row-head h2{margin:0}
.legend{display:flex;gap:14px;font-size:12px;color:var(--ink-2);flex-wrap:wrap}.legend span{display:inline-flex;align-items:center;gap:6px}
.legend .sw{width:14px;height:8px;border-radius:3px;background:var(--c)}.legend .late-sw{background:transparent;border:2px solid var(--bad)}
.legend .tk{width:2px;height:12px;border-radius:1px;background:var(--ink)}
.legend .sw.st-done{background:var(--st-done)}.legend .sw.st-in_progress{background:var(--st-prog)}.legend .sw.st-blocked{background:var(--st-block)}.legend .sw.st-not_started{background:var(--st-not)}
.checks,.att{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:9px}
.checks li{display:grid;grid-template-columns:auto 1fr;column-gap:10px;align-items:start}.checks .sum{grid-column:2;font-size:12.5px;color:var(--ink-2)}
.att li{font-size:13px}.att .pill{margin-right:6px}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;font-weight:500;color:var(--ink-2);font-size:12px;padding:0 10px 10px;white-space:nowrap}
td{padding:8px 10px;border-top:1px solid var(--glass-edge);vertical-align:top}
tbody tr:hover td{background:var(--card)}td.n,th.n{text-align:right;white-space:nowrap}
tr.crit td:first-child{box-shadow:inset 3px 0 0 var(--me)}
.dim{color:var(--ink-3);font-family:var(--f-ui)}.dimwarn{color:var(--warn);font-size:12px}
.scroll{overflow-x:auto}.scroll table{min-width:420px}
.segbar{display:flex;height:16px;border-radius:999px;overflow:hidden;gap:3px}.segbar .seg{display:block;height:100%}
.seg.st-done{background:var(--st-done)}.seg.st-in_progress{background:var(--st-prog)}.seg.st-blocked{background:var(--st-block)}.seg.st-not_started{background:var(--st-not)}
.gantt{width:100%;height:auto;display:block;font-family:var(--f-ui)}
.g-grid{stroke:var(--ink-3);stroke-opacity:.35;stroke-width:1}
.g-day{fill:var(--ink);font:600 12px var(--f-num)}.g-date{fill:var(--ink-2);font:11px var(--f-num)}
.g-label{fill:var(--ink);font-size:12.5px}.g-id{fill:var(--ink-2);font-family:var(--f-num);font-size:11.5px}.g-owner{fill:var(--ink-2);font-size:11.5px}
.g-bar{fill:var(--ink-3)}.g-bar.crit{fill:var(--me)}.g-bar.late{stroke:var(--bad);stroke-width:2.5;stroke-dasharray:5 3}
.g-dep{fill:none;stroke:var(--ink-3);stroke-width:1.2;stroke-opacity:.6}.g-dep.crit{stroke:var(--me);stroke-opacity:.9;stroke-width:1.8}
.g-deadline{stroke:var(--ink);stroke-width:2;stroke-dasharray:6 4}.g-dl{fill:var(--ink-2);font:11px var(--f-num)}
[data-tip]{cursor:help}
.i{flex:none;display:inline-grid;place-items:center;width:15px;height:15px;border-radius:50%;font-size:10px;font-weight:700;line-height:1;border:1px solid currentColor;opacity:.7}
.tip{position:fixed;z-index:30;left:0;top:0;max-width:min(300px,calc(100vw - 24px));padding:11px 13px;border-radius:14px;background:var(--solid);color:var(--solid-fg);font-size:12.5px;line-height:1.5;box-shadow:0 14px 34px -10px var(--shadow);pointer-events:none;opacity:0;transform:translateY(4px);transition:opacity .15s,transform .15s}
.tip.on{opacity:1;transform:none}.tip .t{display:block;font-weight:600;margin-bottom:3px}
.dock{position:fixed;z-index:5;left:50%;transform:translateX(-50%);bottom:calc(16px + env(safe-area-inset-bottom,0px));display:flex;gap:4px;padding:6px;border-radius:var(--r-pill);max-width:calc(100vw - 24px);overflow-x:auto}
.dock button{font:inherit;font-size:13px;font-weight:500;color:var(--ink-2);background:transparent;border:0;padding:9px 15px;border-radius:var(--r-pill);cursor:pointer;transition:background .2s,color .2s;white-space:nowrap}
.dock button:hover{color:var(--ink)}.dock button[aria-current="page"]{background:var(--card-hi);color:var(--ink);box-shadow:0 4px 14px -6px var(--shadow)}
button:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--me);outline-offset:2px}
footer{font-size:11.5px;color:var(--ink-2);text-align:center}
@media (prefers-reduced-motion:reduce){.view.on{animation:none}.card,.tip,.dock button{transition:none}.card.lift:hover{transform:none}}
@media (max-width:860px){.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.bar .chip{display:none}}
@media (max-width:520px){.who span{display:none}.tile .big{font-size:24px}.dock button{padding:9px 11px;font-size:12.5px}}
"""

JS = """
const tip=document.getElementById("tip");
function showTip(el){const h=TIPS[el.dataset.tip];if(!h)return hideTip();tip.innerHTML=h;tip.classList.add("on");
 const r=el.getBoundingClientRect(),t=tip.getBoundingClientRect(),pad=12;
 let left=Math.max(pad,Math.min(r.left+r.width/2-t.width/2,innerWidth-t.width-pad)),top=r.top-t.height-10;
 if(top<pad)top=Math.min(r.bottom+10,innerHeight-t.height-pad);tip.style.left=left+"px";tip.style.top=Math.max(pad,top)+"px"}
function hideTip(){tip.classList.remove("on")}
document.addEventListener("pointerover",ev=>{if(ev.pointerType!=="mouse")return;const el=ev.target.closest("[data-tip]");el?showTip(el):hideTip()});
document.addEventListener("click",ev=>{const el=ev.target.closest("[data-tip]");el?showTip(el):hideTip()});
document.addEventListener("focusin",ev=>{const el=ev.target.closest("[data-tip]");if(el)showTip(el)});
document.addEventListener("focusout",hideTip);document.addEventListener("keydown",ev=>{if(ev.key==="Escape")hideTip()});
addEventListener("scroll",hideTip,{passive:true});
const views=[...document.querySelectorAll(".view")];
function show(name,keep){if(!views.some(v=>v.id==="v-"+name))name="overview";hideTip();
 views.forEach(v=>{const on=v.id==="v-"+name;v.hidden=!on;v.classList.toggle("on",on)});
 document.querySelectorAll(".dock button").forEach(b=>b.dataset.view===name?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"));
 if(!keep){try{history.replaceState(null,"","#"+name)}catch(_){}scrollTo({top:0})}}
document.querySelectorAll(".dock button").forEach(b=>b.addEventListener("click",()=>show(b.dataset.view)));
addEventListener("hashchange",()=>show(location.hash.slice(1),true));
const root=document.documentElement,tbtn=document.getElementById("theme"),order=["auto","light","dark"];
function setTheme(m){if(m==="auto")root.removeAttribute("data-theme");else root.setAttribute("data-theme",m);tbtn.textContent="Theme: "+m;
 try{localStorage.setItem("glclose-theme",m)}catch(_){}}
let mode="auto";try{mode=localStorage.getItem("glclose-theme")||"auto"}catch(_){}
const q=new URLSearchParams(location.search).get("theme");if(order.includes(q))mode=q;
setTheme(mode);tbtn.addEventListener("click",()=>setTheme(order[(order.indexOf(root.getAttribute("data-theme")||"auto")+1)%3]));
show(location.hash.slice(1),true);
"""

DOCK = [("overview", "Overview"), ("calendar", "Calendar"), ("tieouts", "Tie-outs"), ("entries", "Entries"),
        ("flux", "Flux"), ("status", "Status")]


def render_html(run: CloseRun) -> str:
    cfg = run.cfg
    views = build_views(run)
    body = "".join(f'<div class="view" id="v-{k}"{"" if k == "overview" else " hidden"}>{v}</div>' for k, v in views.items())
    initials = "".join(w[0] for w in cfg.company.split()[:2]).upper()
    dock = "".join(f'<button type="button" data-view="{k}">{label}</button>' for k, label in DOCK)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Close Report {cfg.period}</title><meta name="description" content="Month-end close report generated by gl-close">
<style>{CSS}</style></head><body>
<div class="room" aria-hidden="true"><i class="panel"></i><i class="shelf"></i><i class="window"></i><i class="wallcal"></i><i class="lamp"></i><i class="sofa"></i><i class="plant"></i><i class="table"></i></div>
<div class="app">
<header class="bar glass"><div class="who"><b>{e(initials)}</b><span>{e(cfg.company)}</span></div>
<div class="mid"><span class="orb" aria-hidden="true"></span>Month-end close for {cfg.period}, generated by gl-close</div>
<span class="chip">TB, schedules, tasks as of {cfg.period.end}</span><button class="theme" id="theme" type="button">Theme: auto</button></header>
<main class="stage glass" id="stage">{body}</main>
<footer>gl-close portfolio project. Not accounting advice; not reviewed by an accountant.</footer>
</div>
<nav class="dock glass" aria-label="Views">{dock}</nav>
<div class="tip" id="tip" role="tooltip"></div>
<script>const TIPS={json.dumps(TIPS)};{JS}</script>
</body></html>
"""
