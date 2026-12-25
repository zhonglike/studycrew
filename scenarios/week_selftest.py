#!/usr/bin/env python3
"""Realistic one-week homework scenario self-test for StudyCrew.

Simulates a middle-school student's week: 14 assignments land across
Mon-Sun (one already overdue, one big essay, an exam review, small daily
drills). Runs the full crew pipeline end to end:

  intake -> Triage -> Planner -> Auditor -> morning report
  -> finish day-1 steps -> checkpoint reload -> next-morning report

Every invariant is asserted; the script exits non-zero on any failure
and writes WEEK_SELFTEST.md next to itself as evidence.

Run:  python3 scenarios/week_selftest.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from studycrew import Auditor, Captain, Planner, Triage  # noqa: E402

MONDAY = date(2026, 12, 21)          # fixed "today" so results are stable
BUDGET = 150                          # minutes of homework time per day

# (title, subject, due offset in days from Monday, est minutes, difficulty)
WEEK = [
    ("Chinese recitation check", "Chinese", -1, 30, 2),     # overdue!
    ("Math problem set ch.7", "Math", 0, 90, 4),            # due today
    ("English vocabulary unit 6", "English", 0, 25, 1),
    ("Physics worksheet: forces", "Physics", 1, 60, 3),
    ("Chinese essay draft", "Chinese", 2, 120, 4),
    ("English reading comprehension", "English", 2, 40, 2),
    ("Math weekly quiz review", "Math", 3, 75, 4),
    ("Biology diagram labeling", "Biology", 3, 35, 2),
    ("History timeline notes", "History", 4, 50, 2),
    ("English essay: my hometown", "English", 5, 150, 5),  # the big one
    ("Physics lab report", "Physics", 5, 80, 3),
    ("Geography map exercise", "Geography", 6, 45, 2),
    ("Math chapter test review", "Math", 6, 80, 5),
    ("Art sketch homework", "Art", 6, 30, 1),
]


def check(name: str, cond: bool, detail: str = "") -> str:
    status = "PASS" if cond else "FAIL"
    line = f"- [{status}] {name}" + (f" — {detail}" if detail else "")
    print(line)
    if not cond:
        raise AssertionError(line)
    return line


def main() -> int:
    checks: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        state = os.path.join(tmp, "week-state.json")
        cap = Captain(state)
        cap.minutes_per_day = BUDGET
        for title, subject, offset, minutes, diff in WEEK:
            cap.add(title, subject,
                    (MONDAY + timedelta(days=offset)).isoformat(),
                    minutes, diff)
        cap.save()

        # ---- morning 1: triage -> plan -> audit -> report -------------
        ranked = Triage.run(list(cap.items), MONDAY)
        plan = Planner.schedule(ranked, MONDAY, BUDGET)
        warnings = Auditor.audit(ranked, plan, MONDAY, BUDGET)
        report1 = cap.report(MONDAY)

        checks.append(check(
            "intake: 14 assignments recorded",
            len(cap.items) == 14, f"total {sum(w[3] for w in WEEK)} min"))
        checks.append(check(
            "triage: overdue item ranks first",
            ranked[0].title == "Chinese recitation check",
            f"top priority {ranked[0].priority}"))
        checks.append(check(
            "triage: due-today math outranks weekend art",
            [a.title for a in ranked].index("Math problem set ch.7")
            < [a.title for a in ranked].index("Art sketch homework")))
        by_day: dict[str, int] = {}
        for block in plan:
            by_day[block["date"]] = by_day.get(block["date"], 0) + block["minutes"]
        checks.append(check(
            "planner: no day exceeds the daily budget",
            all(total <= BUDGET for total in by_day.values()),
            ", ".join(f"{d}: {t}min" for d, t in sorted(by_day.items()))))
        checks.append(check(
            "planner: every step is focus-sized (<=45 min)",
            all(b["minutes"] <= Planner.MAX_BLOCK for b in plan),
            f"{len(plan)} steps"))
        checks.append(check(
            "planner: planned minutes == total estimated minutes",
            sum(b["minutes"] for b in plan) == sum(w[3] for w in WEEK)))
        essay_steps = [b for b in plan
                       if b["assignment"] == "English essay: my hometown"]
        checks.append(check(
            "planner: 150-min essay split into >=4 phased steps",
            len(essay_steps) >= 4
            and any("Understand" in b["step"] for b in essay_steps)
            and any("Check" in b["step"] for b in essay_steps),
            f"{len(essay_steps)} steps"))
        checks.append(check(
            "auditor: overdue item flagged",
            any(w.startswith("OVERDUE") and "recitation" in w
                for w in warnings),
            "; ".join(warnings) or "no warnings"))
        checks.append(check(
            "auditor: EDF plan has no avoidable deadline risk "
            "(only the already-overdue item)",
            [w for w in warnings if w.startswith("DEADLINE RISK")]
            == [w for w in warnings
                if w.startswith("DEADLINE RISK") and "recitation" in w]))
        checks.append(check(
            "auditor: no overload warnings in a feasible week",
            not any(w.startswith("OVERLOAD") for w in warnings)))
        for section in ("Priority queue (Triage)", "Plan (Planner)",
                        "Audit (Auditor)", "Captain:"):
            checks.append(check(f"morning report has '{section}' section",
                                section in report1))

        # ---- student works day 1, then the process "dies" -------------
        day1 = [b for b in plan if b["date"] == MONDAY.isoformat()]
        done_titles = set()
        for block in day1:
            item = next(a for a in cap.items
                        if a.title == block["assignment"])
            idx = next(i for i, s in enumerate(item.steps)
                       if s["title"] == block["step"] and not s["done"])
            cap.complete_step(item.id, idx)
            done_titles.add(block["step"])
        checks.append(check(
            "day 1: all planned steps completable via checkpoint",
            len(done_titles) == len(day1), f"{len(day1)} steps done"))

        # ---- morning 2: fresh process, resume from checkpoint ---------
        cap2 = Captain(state)                     # reload = restart
        tuesday = MONDAY + timedelta(days=1)
        ranked2 = Triage.run(list(cap2.items), tuesday)
        plan2 = Planner.schedule(ranked2, tuesday, BUDGET)
        report2 = cap2.report(tuesday)
        checks.append(check(
            "resume: checkpoint reload keeps all 14 assignments",
            len(cap2.items) == 14))
        checks.append(check(
            "resume: finished steps are never replanned",
            not any(b["step"] in done_titles for b in plan2)))
        remaining = sum(w[3] for w in WEEK) - sum(b["minutes"] for b in day1)
        checks.append(check(
            "resume: remaining planned minutes shrink by day-1 work",
            sum(b["minutes"] for b in plan2) == remaining,
            f"{remaining} min left"))
        checks.append(check(
            "morning 2 report generated from resumed state",
            tuesday.isoformat() in report2))

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "WEEK_SELFTEST.md")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# StudyCrew one-week scenario self-test\n\n"
                 f"Fixed Monday {MONDAY.isoformat()}, budget {BUDGET} min/day, "
                 f"{len(WEEK)} assignments, "
                 f"{sum(w[3] for w in WEEK)} total minutes "
                 "(1 overdue, 1x150-min essay, exam reviews, daily drills).\n\n"
                 "## Checks\n\n" + "\n".join(checks) +
                 f"\n\n**{len(checks)}/{len(checks)} checks passed.**\n\n"
                 "## Morning report (day 1)\n\n```\n" + report1 + "\n```\n\n"
                 "## Morning report (day 2, after checkpoint resume)\n\n```\n"
                 + report2 + "\n```\n")
    print(f"\n{len(checks)}/{len(checks)} checks passed -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
