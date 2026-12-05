# gl-close

Month-end close checklist and accrual engine for small accounting teams. Python 3.11+, standard library only at run time.

> **Portfolio project.** This is not accounting advice, it has not been reviewed by an accountant, and it is not affiliated with any ERP, general ledger or close-management software vendor. The demo company and every number in it are synthetic.

Give it a chart of accounts, a trial balance, a list of recurring accruals and schedules, and the close task list. It gives back:

- **Journal entries**: balanced entries for accruals, their auto-reversals on day 1 of the next period, prepaid amortization and deferred revenue releases, exported as an import-ready CSV.
- **A close calendar**: business days with a holiday list, earliest start and finish for every task, critical path, slack, late tasks against the close deadline (for example BD5), and owners booked over capacity on a day.
- **Tie-outs**: trial balance balances, balance sheet roll-forward, subledger to GL control accounts (AP, AR, fixed assets) with tolerance, accrual reversal completeness, prepaid and deferred balances against their schedules, and flux variances that still need an explanation.
- **Status**: a progress view of the task status file (not started, in progress, done, blocked).
- **Output** as text, CSV, JSON, Markdown, or one self-contained HTML report with a Gantt chart.

![Overview, light theme](docs/overview-light.png)

| Dark theme | Close calendar |
|---|---|
| ![Overview, dark theme](docs/overview-dark.png) | ![Close calendar Gantt with critical path](docs/calendar-gantt.png) |

The full example report is [docs/example-report.html](docs/example-report.html) (one file, no external fonts, scripts or images; light and dark with a toggle; honors `prefers-reduced-motion`).

## Install

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

**Package name.** The distribution name is `gl-close`. A check of `https://pypi.org/pypi/gl-close/json` on 2026-12-05 returned 404, so the name was unclaimed then. Nothing has been published to PyPI.

## Quick start

```bash
gl-close demo                       # headline numbers for the synthetic company
gl-close demo --out out/            # inputs plus entries.csv, calendar.csv, flux.csv, report.md/json/html
gl-close entries  -c close.toml -f csv -o je_import.csv
gl-close calendar -c close.toml
gl-close tieout   -c close.toml     # exit code 1 when any check fails
gl-close flux     -c close.toml -f md
gl-close status   -c close.toml
gl-close tieout   -c close.toml -f html -o report.html    # html always renders the full report
```

Every section command takes `--format text|csv|json|md|html`, `--output FILE` and `--period YYYY-MM` (overrides the TOML). Exit codes: `0` ok, `1` tie-outs failed or the task list has a cycle or missing dependency, `2` input error.

## Demo results

`gl-close demo` runs the December 2026 close of a synthetic ceramics company (25 accounts, 14 close tasks, five owners):

| Section | Result |
|---|---|
| Journal entries | 13, all balanced: 4 accruals ($28,760.81), 4 reversals dated 2027-01-01, 3 prepaid amortizations ($2,517.45), 2 deferred revenue releases ($4,712.71) |
| Critical path | T01 -> T05 -> T10 -> T11 -> T12 -> T13 -> T14, 41 hours, 6 business days |
| Deadline | BD5 is Friday 2027-01-08 (Jan 1 holiday skipped). T14 finishes BD6, so it is flagged late |
| Overload | Marco and Priya each have 9 hours on BD1 against 8 hours of capacity |
| Tie-outs | 3 of 6 pass. TB balances, roll-forward and schedules pass. AR subledger is off $412.50 (AP is off $0.40, inside the $1.00 tolerance). The November GRNI accrual was never reversed. Two flux items are unexplained |
| Flux | 5 accounts over $5,000 and 10%; 3 explained, 2 (1200 AR, 5000 COGS) still need an explanation |
| Status | 23.5% of 68 planned hours done; T11 is marked in progress while its dependencies are open |

The failures are planted on purpose so every check shows both outcomes.

## Inputs

A close package is one TOML file that names CSV files next to it. See [`src/gl_close/demo_data/`](src/gl_close/demo_data/) for a complete example.

```toml
company = "Example Co"
period = "2026-12"

[files]
accounts = "accounts.csv"            # account,name,type,control   (type: asset|liability|equity|revenue|expense)
trial_balance = "trial_balance.csv"  # period,account,debit,credit  (ending balances; needs this period and the prior one)
activity = "activity.csv"            # period,account,debit,credit  (the period's movement, before close entries)
subledgers = "subledgers.csv"        # period,control,accounts,balance   (accounts joined by ';', balance in normal sign)
receipts = "po_receipts.csv"         # po,vendor,accrual_id,period,received,invoiced
posted_journal = "posted_journal.csv"# same columns as the JE export; used for the reversal check
tasks = "tasks.csv"                  # id,name,owner,hours,due_bd,depends   (depends joined by ';')
status = "status.csv"                # task_id,status,note
flux_explanations = "flux_explanations.csv"  # account,explanation

[calendar]
holidays = ["2027-01-01"]
deadline_bd = 5
capacity_hours = 8

[tieout]
subledger_tolerance = "1.00"
schedule_tolerance = "0.01"

[flux]
abs_threshold = "5000.00"
pct_threshold = 10
rule = "and"                         # "and": both thresholds; "or": either

[[accrual]]                          # method: fixed | run_rate | po
id = "UTIL"
name = "Utilities, unbilled"
method = "run_rate"
history = ["2180.40", "2264.15", "2391.72"]
periods = 3
debit = "6200"
credit = "2100"

[[prepaid]]                          # also [[deferred_revenue]] with liability_account / revenue_account
id = "INS"
amount = "14400.00"
start = "2026-07-15"
months = 12
convention = "daily"                 # or "full_month"
asset_account = "1300"
expense_account = "6500"
```

Write amounts in TOML as strings (`"4500.00"`). Floats are accepted but go through `repr()` first.

## Conventions

These are the rules the engine follows. Your policy may differ; check before relying on them.

- **Money** is `Decimal`, rounded half-up to cents. A schedule's slices are rounded one at a time and **the last slice absorbs the residue**, so every schedule totals its contract amount exactly.
- **Accrual methods.** `fixed` posts the amount. `run_rate` posts the mean of the last `periods` values in `history`. `po` posts, per receipt line in the period, received minus invoiced when positive (over-invoiced lines add nothing).
- **Auto-reversal.** Each accrual is dated the last day of the period, with a mirrored reversal dated the first calendar day of the next period (even when that day is a holiday, since it is a posting date, not a work day).
- **Prepaid and deferred revenue conventions.**
  - `full_month`: the start month counts as a whole month whatever the start day. A 12-month schedule gets 12 equal slices.
  - `daily`: service runs from the start date up to, not including, the same day number `months` later (clamped to month end, so Jan 31 + 1 month ends Feb 28). Each calendar month gets amount x its service days / total days. A mid-month start gives a partial first and last month. Example: $3,250.00 from 2026-12-10 for 3 months is 90 days, so December (22 days) is $794.44, January $1,119.44, February $1,011.11 and March takes the residue, $325.01.
- **Business days.** Monday to Friday minus the holiday list. BD1 is the first business day after period end.
- **Scheduling.** Task hours are laid end to end from the start of BD1; a day holds `capacity_hours`. A task that ends exactly at hour 8 finishes on BD1. Tasks start as soon as all dependencies finish (critical path method, forward and backward pass). Slack is late start minus early start; critical tasks have zero slack. Owner capacity is **checked, not enforced**: overloads are reported so someone can move work.
- **Tie-outs run on the adjusted trial balance**: this period's TB plus the generated entries dated inside the period.
- **Flux** compares ending balances for balance sheet accounts and the period's activity for income statement accounts (TB balances for P&L are usually year to date). Amounts are in normal-balance sign, so revenue going up is a positive variance. A balance that was zero last period counts as over the percent line.
- **Sign.** Internally balances are net debit (debit minus credit). Subledger balances and report columns for schedules and flux use the account's normal sign.

## Evaluation / limits

What is tested (148 tests, run on Python 3.14 on Windows and Python 3.11 on Linux):

- Every generated entry balances: a randomized property test over 150 generated configurations of accruals and schedules.
- Schedules total exactly: 300 random schedules across both conventions; plus hand-computed partial months (the $3,250 example above and a 365-day insurance policy).
- Reversals mirror accruals line for line and land on day 1 of the next period.
- Business-day math across weekends, Thanksgiving, Christmas, New Year's Day, MLK Day, month ends and a leap year.
- Critical path, slack and day mapping on hand-built graphs, cycle detection with the cycle reported, missing and self dependencies.
- Each tie-out with a passing and a failing case; flux thresholds for both rules; the CLI in every format; HTML escaping and the no-external-resources rule.

What it does not do:

- **It does not post anything.** It writes entries for you to import. Posting, approval and audit trail stay in your ledger.
- **No resource leveling.** Overloads are flagged, not rescheduled, so the critical path assumes every owner can work in parallel.
- **Hours, not clock times.** Tasks are scheduled in working hours within business days; there are no time zones, part days off, or per-person calendars.
- **One currency**, no FX revaluation, no intercompany eliminations, no multi-entity consolidation.
- **Run-rate accruals are a plain mean** of the history you supply; no seasonality or trend.
- **Reversal check** matches on the `reverses` field and on mirrored lines. Manual reversals that do not reference the original entry will be reported as missing.
- **Fixed assets** are only reconciled at the control-account level; there is no depreciation engine here.
- The demo data is synthetic and small. The engine has not been run against a real company's books.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest -q
```

CI runs ruff and pytest on Ubuntu and Windows with Python 3.11 and 3.14 (`.github/workflows/ci.yml`).

## Related projects

- [je-testing](https://github.com/chasebuilds/je-testing): journal entry testing for audits
- [fixed-assets](https://github.com/chasebuilds/fixed-assets): fixed asset register and depreciation
- [bank-rules](https://github.com/chasebuilds/bank-rules): bank feed rule engine with conflict and shadowing lint
- [inv-valuation](https://github.com/chasebuilds/inv-valuation): inventory costing and journal entries

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 chasebuilds.
