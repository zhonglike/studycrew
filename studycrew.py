#!/usr/bin/env python3
"""StudyCrew — a four-agent homework + education-budget duty crew.

Agents:
  Triage   scores every assignment (deadline pressure, difficulty, size)
           and every unpaid education expense (due-date pressure, size)
  Planner  splits big assignments into doable steps, lays out time
           blocks, and turns upcoming education costs (tuition, books,
           transport, exam fees...) into a monthly plan with a
           set-aside-per-day savings pace for each bill
  Auditor  checks the plan for overload, deadline risk, category and
           monthly budget overspend, and unpaid fees due soon — exam
           fees are cross-checked against same-subject homework so a
           registration deadline never sneaks past the study plan
  Captain  owns the queue, the money ledger, the atomic checkpoint,
           and the morning report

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

# Education-expense categories a student actually pays for.
EXPENSE_CATEGORIES = ("tuition", "books", "transport", "exam",
                      "supplies", "other")

@dataclass
class Expense:
    id: int
    title: str
    category: str            # one of EXPENSE_CATEGORIES
    amount: float            # in the student's currency units
    due: str                 # ISO date the money is needed by
    paid: bool = False
    paid_date: str = ""      # ISO date, filled when marked paid
    subject: str = ""        # optional link, e.g. exam fee -> "Math"
    priority: float = 0.0    # filled by Triage

def money(amount: float) -> str:
    return f"${amount:,.2f}"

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

    @staticmethod
    def score_expense(e: Expense, today: date) -> float:
        """Unpaid bills: sooner + bigger = louder. Paid bills go quiet."""
        if e.paid:
            return 0.0
        days_left = max(0, (date.fromisoformat(e.due) - today).days)
        urgency = 40.0 / (days_left + 1)
        size = min(e.amount, 500) / 500 * 20
        overdue = 50.0 if date.fromisoformat(e.due) < today else 0.0
        return round(urgency + size + overdue, 2)

    @classmethod
    def run_expenses(cls, expenses: list[Expense],
                     today: date) -> list[Expense]:
        for e in expenses:
            e.priority = cls.score_expense(e, today)
        return sorted(expenses, key=lambda e: (-e.priority, e.due, e.id))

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

    @staticmethod
    def finance_plan(expenses: list[Expense], today: date,
                     monthly_budget: float,
                     category_budgets: dict) -> dict:
        """Monthly education-spending plan for the month containing today.

        Counts every expense due this month (paid or not — the money is
        committed either way) per category, compares against the
        category and total monthly budgets, and for each unpaid bill
        still ahead computes the set-aside-per-day pace that reaches
        the full amount by its due date.
        """
        month = today.strftime("%Y-%m")
        by_category: dict[str, float] = {}
        due_this_month = []
        for e in expenses:
            if e.due[:7] == month:
                due_this_month.append(e)
                by_category[e.category] = round(
                    by_category.get(e.category, 0.0) + e.amount, 2)
        total = round(sum(by_category.values()), 2)
        savings = []
        for e in sorted((x for x in expenses if not x.paid),
                        key=lambda x: (x.due, x.id)):
            days_left = (date.fromisoformat(e.due) - today).days
            per_day = round(e.amount / days_left, 2) if days_left > 0 \
                else e.amount
            savings.append({"expense": e.title, "category": e.category,
                            "amount": e.amount, "due": e.due,
                            "days_left": days_left, "per_day": per_day})
        return {"month": month, "by_category": by_category, "total": total,
                "monthly_budget": monthly_budget,
                "remaining": round(monthly_budget - total, 2),
                "category_budgets": dict(category_budgets),
                "due_this_month": due_this_month, "savings": savings}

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

    @staticmethod
    def audit_finance(expenses: list[Expense], finance: dict,
                      items: list[Assignment], today: date) -> list[str]:
        """Overspend, due-soon, and homework-linked fee warnings."""
        warnings = []
        for cat, spent in sorted(finance["by_category"].items()):
            cap = finance["category_budgets"].get(cat)
            if cap is not None and spent > cap:
                warnings.append(
                    f"OVERSPEND {cat}: {money(spent)} planned in "
                    f"{finance['month']}, category budget {money(cap)}")
            elif cap is not None and cap > 0 and spent >= 0.9 * cap:
                warnings.append(
                    f"NEAR LIMIT {cat}: {money(spent)} of {money(cap)} "
                    f"category budget used in {finance['month']}")
        if finance["monthly_budget"] > 0 and \
                finance["total"] > finance["monthly_budget"]:
            warnings.append(
                f"MONTHLY OVERSPEND {finance['month']}: "
                f"{money(finance['total'])} planned, monthly budget "
                f"{money(finance['monthly_budget'])} "
                f"(over by {money(-finance['remaining'])})")
        for e in expenses:
            if e.paid:
                continue
            days_left = (date.fromisoformat(e.due) - today).days
            if days_left < 0:
                warnings.append(
                    f"UNPAID OVERDUE '{e.title}' ({e.category}): "
                    f"{money(e.amount)} was due {e.due}")
            elif days_left <= 7:
                warnings.append(
                    f"PAY SOON '{e.title}' ({e.category}): "
                    f"{money(e.amount)} due {e.due} "
                    f"({days_left} day(s) left)")
            # Linkage: an unpaid exam fee whose subject is on the study
            # plan — paying late can lock the student out of the exam
            # they are actively preparing for.
            if e.category == "exam" and e.subject and days_left >= 0:
                linked = [a for a in items if not a.done
                          and a.subject.lower() == e.subject.lower()]
                if linked:
                    warnings.append(
                        f"EXAM FEE LINK '{e.title}': {money(e.amount)} "
                        f"due {e.due}; {len(linked)} {e.subject} "
                        f"assignment(s) on the study plan — pay before "
                        f"the registration deadline")
        return warnings

class Captain:
    """Owns state: atomic checkpoint, resume, and the report."""

    def __init__(self, path: str):
        self.path = path
        self.items: list[Assignment] = []
        self.expenses: list[Expense] = []
        self.next_id = 1
        self.next_expense_id = 1
        self.minutes_per_day = 120
        self.monthly_budget = 0.0        # 0 = not set yet
        self.category_budgets: dict[str, float] = {}
        self.load()

    # -- checkpoint ------------------------------------------------------
    def load(self) -> None:
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.items = [Assignment(**d) for d in data["items"]]
            self.next_id = data["next_id"]
            self.minutes_per_day = data.get("minutes_per_day", 120)
            # Finance fields default cleanly so pre-finance checkpoints
            # (homework only) still resume without migration.
            self.expenses = [Expense(**d) for d in data.get("expenses", [])]
            self.next_expense_id = data.get("next_expense_id", 1)
            self.monthly_budget = data.get("monthly_budget", 0.0)
            self.category_budgets = data.get("category_budgets", {})

    def save(self) -> None:
        data = {"items": [asdict(a) for a in self.items],
                "next_id": self.next_id,
                "minutes_per_day": self.minutes_per_day,
                "expenses": [asdict(e) for e in self.expenses],
                "next_expense_id": self.next_expense_id,
                "monthly_budget": self.monthly_budget,
                "category_budgets": self.category_budgets,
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

    def add_expense(self, title, category, amount, due,
                    subject="") -> Expense:
        date.fromisoformat(due)             # validate early, fail loud
        if category not in EXPENSE_CATEGORIES:
            raise ValueError(
                f"category must be one of {', '.join(EXPENSE_CATEGORIES)}")
        if amount <= 0:
            raise ValueError("amount must be positive")
        e = Expense(self.next_expense_id, title, category,
                    round(float(amount), 2), due, subject=subject)
        self.next_expense_id += 1
        self.expenses.append(e)
        self.save()
        return e

    def pay_expense(self, expense_id: int,
                    today: date | None = None) -> Expense:
        for e in self.expenses:
            if e.id == expense_id:
                e.paid = True
                e.paid_date = (today or date.today()).isoformat()
                self.save()
                return e
        raise KeyError(f"no expense #{expense_id}")

    def set_money_budget(self, monthly: float | None = None,
                         category: str | None = None,
                         amount: float | None = None) -> None:
        if monthly is not None:
            if monthly < 0:
                raise ValueError("monthly budget cannot be negative")
            self.monthly_budget = round(float(monthly), 2)
        if category is not None:
            if category not in EXPENSE_CATEGORIES:
                raise ValueError(
                    f"category must be one of "
                    f"{', '.join(EXPENSE_CATEGORIES)}")
            if amount is None or amount < 0:
                raise ValueError("category budget cannot be negative")
            self.category_budgets[category] = round(float(amount), 2)
        self.save()

    def finance(self, today: date) -> dict:
        return Planner.finance_plan(self.expenses, today,
                                    self.monthly_budget,
                                    self.category_budgets)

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
        if self.expenses or self.monthly_budget:
            finance = self.finance(today)
            ranked_exp = Triage.run_expenses(list(self.expenses), today)
            lines += ["", f"## Education budget (Planner) — {finance['month']}",
                      f"Monthly budget: {money(finance['monthly_budget'])} · "
                      f"planned {money(finance['total'])} · "
                      f"remaining {money(finance['remaining'])}"]
            for cat in EXPENSE_CATEGORIES:
                if cat in finance["by_category"]:
                    cap = finance["category_budgets"].get(cat)
                    cap_txt = f" / budget {money(cap)}" if cap is not None else ""
                    lines.append(f"- {cat}: "
                                 f"{money(finance['by_category'][cat])}{cap_txt}")
            lines += ["", "### Bills by urgency (Triage)"]
            for e in ranked_exp:
                mark = f"paid {e.paid_date}" if e.paid else f"due {e.due}"
                link = f", linked subject {e.subject}" if e.subject else ""
                lines.append(f"- [{e.priority:>6}] #{e.id} {e.title} "
                             f"({e.category}, {money(e.amount)}, {mark}{link})")
            lines += ["", "### Set-aside pace (Planner)"]
            lines += [f"- {s['expense']}: save {money(s['per_day'])}/day "
                      f"for {s['days_left']} day(s) to reach "
                      f"{money(s['amount'])} by {s['due']}"
                      for s in finance["savings"]] or ["- nothing unpaid"]
            fin_warnings = Auditor.audit_finance(
                self.expenses, finance, ranked, today)
            lines += ["", "### Money audit (Auditor)"]
            lines += [f"- ⚠ {w}" for w in fin_warnings] or \
                     ["- ✅ spending fits the budget, no fee due soon"]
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
    x = sub.add_parser("expense", help="add an education expense")
    x.add_argument("title")
    x.add_argument("--category", required=True, choices=EXPENSE_CATEGORIES)
    x.add_argument("--amount", type=float, required=True)
    x.add_argument("--due", required=True, help="YYYY-MM-DD")
    x.add_argument("--subject", default="",
                   help="link to a subject, e.g. exam fee for Math")
    pay = sub.add_parser("pay", help="mark an expense paid: pay <id>")
    pay.add_argument("id", type=int)
    mb = sub.add_parser("money-budget",
                        help="set monthly / category money budget")
    mb.add_argument("--monthly", type=float)
    mb.add_argument("--category", choices=EXPENSE_CATEGORIES)
    mb.add_argument("--amount", type=float)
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
    elif args.cmd == "expense":
        e = cap.add_expense(args.title, args.category, args.amount,
                            args.due, args.subject)
        print(f"added expense #{e.id} {e.title} "
              f"({e.category}, {money(e.amount)}, due {e.due})")
    elif args.cmd == "pay":
        e = cap.pay_expense(args.id)
        print(f"expense #{e.id} {e.title} paid {money(e.amount)}")
    elif args.cmd == "money-budget":
        cap.set_money_budget(monthly=args.monthly, category=args.category,
                             amount=args.amount)
        print(f"monthly budget {money(cap.monthly_budget)} · "
              f"category budgets {cap.category_budgets}")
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
        cap.set_money_budget(monthly=300)
        cap.set_money_budget(category="exam", amount=60)
        cap.set_money_budget(category="transport", amount=50)
        bills = [("Math olympiad registration", "exam", 45, 5, "Math"),
                 ("Monthly bus pass", "transport", 38, 3, ""),
                 ("Physics workbook", "books", 24, 9, "Physics"),
                 ("English exam fee", "exam", 30, 20, "English"),
                 ("Notebook + stationery refill", "supplies", 12, 2, "")]
        for title, category, amount, in_days, subject in bills:
            cap.add_expense(title, category, amount,
                            (today + timedelta(days=in_days)).isoformat(),
                            subject)
        print(cap.report(today))
    else:
        print(cap.report())
    return 0

if __name__ == "__main__":
    sys.exit(main())
