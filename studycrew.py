#!/usr/bin/env python3
"""StudyCrew — a four-agent homework duty crew for students.

Agents:
  Triage   scores every assignment (deadline pressure, difficulty, size)
  Planner  splits big assignments into doable steps and lays out time blocks
  Auditor  checks the plan for overload and deadline risk
  Captain  owns the queue, the atomic checkpoint, and the morning report

Pure Python standard library. No network, no API key, no paid services.
State lives in one JSON checkpoint written atomically (tmp + fsync +
os.replace), so killing the process mid-run and rerunning resumes exactly
where it left off; finished steps are never redone.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------- model

@dataclass
class Assignment:
    id: int
    title: str
    subject: str
    due: str                 # ISO date, e.g. 2026-12-25
    est_minutes: int         # student's own estimate
    difficulty: int = 3      # 1 (easy) .. 5 (hard)
    done: bool = False
    priority: float = 0.0    # filled by Triage
    steps: list = field(default_factory=list)  # filled by Planner

@dataclass
class Step:
    title: str
    minutes: int
    done: bool = False

# ---------------------------------------------------------------- agents

class Triage:
    """Scores assignments so the most urgent/valuable work surfaces first."""

    @staticmethod
    def score(a: Assignment, today: date) -> float:
        days_left = max(0, (date.fromisoformat(a.due) - today).days)
        urgency = 40.0 / (days_left + 1)          # due today >> due next week
        effort = min(a.est_minutes, 240) / 240 * 20
        hard = a.difficulty * 6
        overdue = 50.0 if date.fromisoformat(a.due) < today and not a.done else 0.0
        return round(urgency + effort + hard + overdue, 2)

    @classmethod
    def run(cls, items: list[Assignment], today: date) -> list[Assignment]:
        for a in items:
            a.priority = cls.score(a, today)
        return sorted(items, key=lambda a: (-a.priority, a.due, a.id))

class Planner:
    """Splits an assignment into focus-sized steps (<= 45 min each)."""

    MAX_BLOCK = 45
    PHASES = ["Understand & outline", "Work through it", "Check & polish"]

    @classmethod
    def split(cls, a: Assignment) -> list[Step]:
        if a.est_minutes <= cls.MAX_BLOCK:
            return [Step(a.title, a.est_minutes)]
        n = -(-a.est_minutes // cls.MAX_BLOCK)          # ceil
        base, rem = divmod(a.est_minutes, n)
        steps = []
        for i in range(n):
            phase = cls.PHASES[min(i * len(cls.PHASES) // n, len(cls.PHASES) - 1)]
            steps.append(Step(f"{a.title} — {phase} ({i + 1}/{n})",
                              base + (1 if i < rem else 0)))
        return steps

    @classmethod
    def schedule(cls, items: list[Assignment], today: date,
                 minutes_per_day: int) -> list[dict]:
        """Greedy day-by-day plan, earliest-deadline-first.

        Triage ranking answers "what matters most"; scheduling must also
        respect due dates or a hard-but-distant assignment starves an
        easy one due tomorrow. EDF order (ties broken by triage
        priority) keeps every feasible week feasible; the Auditor then
        only flags risks that no ordering could avoid.
        """
        plan, day, budget = [], today, minutes_per_day
        for a in sorted(items, key=lambda x: (x.due, -x.priority, x.id)):
            if a.done:
                continue
            if not a.steps:
                a.steps = [asdict(s) for s in cls.split(a)]
            for s in a.steps:
                if s["done"]:
                    continue
                if s["minutes"] > budget and budget < minutes_per_day:
                    day += timedelta(days=1)
                    budget = minutes_per_day
                plan.append({"date": day.isoformat(), "assignment": a.title,
                             "step": s["title"], "minutes": s["minutes"]})
                budget -= s["minutes"]
        return plan

class Auditor:
    """Flags overload and deadline risk in a plan."""

    @staticmethod
    def audit(items: list[Assignment], plan: list[dict], today: date,
              minutes_per_day: int) -> list[str]:
        warnings = []
        by_day: dict[str, int] = {}
        last_day: dict[str, str] = {}
        for block in plan:
            by_day[block["date"]] = by_day.get(block["date"], 0) + block["minutes"]
            last_day[block["assignment"]] = block["date"]
        for d, total in sorted(by_day.items()):
            if total > minutes_per_day:
                warnings.append(
                    f"OVERLOAD {d}: {total} min planned, budget {minutes_per_day} min")
        for a in items:
            if a.done:
                continue
            finish = last_day.get(a.title)
            if finish and finish > a.due:
                warnings.append(
                    f"DEADLINE RISK '{a.title}': plan finishes {finish}, due {a.due}")
            if date.fromisoformat(a.due) < today:
                warnings.append(f"OVERDUE '{a.title}': due {a.due}")
        return warnings

class Captain:
    """Owns state: atomic checkpoint, resume, and the report."""

    def __init__(self, path: str):
        self.path = path
        self.items: list[Assignment] = []
        self.next_id = 1
        self.minutes_per_day = 120
        self.load()

    # -- checkpoint ------------------------------------------------------
    def load(self) -> None:
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.items = [Assignment(**d) for d in data["items"]]
            self.next_id = data["next_id"]
            self.minutes_per_day = data.get("minutes_per_day", 120)

    def save(self) -> None:
        data = {"items": [asdict(a) for a in self.items],
                "next_id": self.next_id,
                "minutes_per_day": self.minutes_per_day,
                "saved_at": datetime.now().isoformat(timespec="seconds")}
        directory = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)      # atomic: old or new, never torn
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # -- operations ------------------------------------------------------
    def add(self, title, subject, due, est_minutes, difficulty=3) -> Assignment:
        date.fromisoformat(due)             # validate early, fail loud
        if not 1 <= difficulty <= 5:
            raise ValueError("difficulty must be 1..5")
        if est_minutes <= 0:
            raise ValueError("est_minutes must be positive")
        a = Assignment(self.next_id, title, subject, due, est_minutes, difficulty)
        self.next_id += 1
        self.items.append(a)
        self.save()
        return a

    def complete_step(self, assignment_id: int, step_index: int) -> None:
        a = self._get(assignment_id)
        if not a.steps:
            a.steps = [asdict(s) for s in Planner.split(a)]
        a.steps[step_index]["done"] = True
        if all(s["done"] for s in a.steps):
            a.done = True
        self.save()

    def _get(self, assignment_id: int) -> Assignment:
        for a in self.items:
            if a.id == assignment_id:
                return a
        raise KeyError(f"no assignment #{assignment_id}")

    def report(self, today: date | None = None) -> str:
        today = today or date.today()
        ranked = Triage.run(list(self.items), today)
        plan = Planner.schedule(ranked, today, self.minutes_per_day)
        warnings = Auditor.audit(ranked, plan, today, self.minutes_per_day)
        lines = [f"# StudyCrew report — {today.isoformat()}",
                 f"Daily budget: {self.minutes_per_day} min", "",
                 "## Priority queue (Triage)"]
        for a in ranked:
            mark = "done" if a.done else f"due {a.due}"
            lines.append(f"- [{a.priority:>6}] #{a.id} {a.title} "
                         f"({a.subject}, ~{a.est_minutes} min, {mark})")
        lines += ["", "## Plan (Planner)"]
        current = None
        for block in plan:
            if block["date"] != current:
                current = block["date"]
                lines.append(f"### {current}")
            lines.append(f"- {block['step']} · {block['minutes']} min")
        lines += ["", "## Audit (Auditor)"]
        lines += [f"- ⚠ {w}" for w in warnings] or ["- ✅ plan fits, no deadline risk"]
        done = sum(1 for a in self.items if a.done)
        lines += ["", f"## Captain: {done}/{len(self.items)} assignments done, "
                      f"checkpoint {self.path}"]
        return "\n".join(lines)

# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="studycrew",
                                description="Four-agent homework duty crew")
    p.add_argument("--state", default="studycrew-state.json",
                   help="checkpoint file (default: studycrew-state.json)")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add an assignment")
    a.add_argument("title"); a.add_argument("--subject", default="General")
    a.add_argument("--due", required=True, help="YYYY-MM-DD")
    a.add_argument("--minutes", type=int, required=True)
    a.add_argument("--difficulty", type=int, default=3)
    d = sub.add_parser("done", help="mark a step done: done <id> <step-index>")
    d.add_argument("id", type=int); d.add_argument("step", type=int)
    b = sub.add_parser("budget", help="set daily study budget in minutes")
    b.add_argument("minutes", type=int)
    sub.add_parser("report", help="triage + plan + audit report")
    sub.add_parser("demo", help="seed sample homework and print a report")
    args = p.parse_args(argv)

    cap = Captain(args.state)
    if args.cmd == "add":
        item = cap.add(args.title, args.subject, args.due,
                       args.minutes, args.difficulty)
        print(f"added #{item.id} {item.title} (due {item.due})")
    elif args.cmd == "done":
        cap.complete_step(args.id, args.step)
        print(f"assignment #{args.id} step {args.step} done")
    elif args.cmd == "budget":
        cap.minutes_per_day = args.minutes
        cap.save()
        print(f"daily budget set to {args.minutes} min")
    elif args.cmd == "demo":
        today = date.today()
        seed = [("Math problem set ch.7", "Math", 1, 90, 4),
                ("English essay draft", "English", 3, 120, 3),
                ("Physics lab report", "Physics", 2, 60, 3),
                ("History reading notes", "History", 5, 40, 2),
                ("Vocabulary review", "English", 0, 25, 1)]
        for title, subject, in_days, minutes, diff in seed:
            cap.add(title, subject,
                    (today + timedelta(days=in_days)).isoformat(), minutes, diff)
        print(cap.report(today))
    else:
        print(cap.report())
    return 0

if __name__ == "__main__":
    sys.exit(main())
