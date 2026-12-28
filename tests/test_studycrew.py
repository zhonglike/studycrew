import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from studycrew import (Assignment, Auditor, Captain, Expense, Planner,
                       Triage)

TODAY = date(2026, 12, 21)

def item(id=1, title="Math", due="2026-12-22", minutes=60, diff=3, done=False):
    return Assignment(id, title, "Math", due, minutes, diff, done)

class TestTriage(unittest.TestCase):
    def test_due_sooner_scores_higher(self):
        soon = Triage.score(item(due="2026-12-21"), TODAY)
        later = Triage.score(item(due="2026-12-28"), TODAY)
        self.assertGreater(soon, later)

    def test_overdue_boosted(self):
        overdue = Triage.score(item(due="2026-12-20"), TODAY)
        today = Triage.score(item(due="2026-12-21"), TODAY)
        self.assertGreater(overdue, today)

    def test_ranking_order(self):
        items = [item(1, "Later", "2026-12-28"), item(2, "Urgent", "2026-12-21")]
        ranked = Triage.run(items, TODAY)
        self.assertEqual(ranked[0].title, "Urgent")

class TestPlanner(unittest.TestCase):
    def test_small_assignment_single_step(self):
        steps = Planner.split(item(minutes=30))
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].minutes, 30)

    def test_big_assignment_split_within_block_cap(self):
        steps = Planner.split(item(minutes=200))
        self.assertTrue(all(s.minutes <= Planner.MAX_BLOCK for s in steps))
        self.assertEqual(sum(s.minutes for s in steps), 200)

    def test_schedule_respects_daily_budget(self):
        items = Triage.run([item(1, "A", minutes=90),
                            item(2, "B", minutes=90)], TODAY)
        plan = Planner.schedule(items, TODAY, minutes_per_day=120)
        by_day = {}
        for b in plan:
            by_day[b["date"]] = by_day.get(b["date"], 0) + b["minutes"]
        self.assertTrue(all(v <= 120 for v in by_day.values()))

    def test_schedule_earliest_deadline_first(self):
        # Hard-but-distant must not starve easy-but-due-tomorrow.
        hard_later = item(1, "HardLater", due="2026-12-27", minutes=180, diff=5)
        easy_soon = item(2, "EasySoon", due="2026-12-22", minutes=60, diff=1)
        items = Triage.run([hard_later, easy_soon], TODAY)
        plan = Planner.schedule(items, TODAY, minutes_per_day=120)
        self.assertEqual(plan[0]["assignment"], "EasySoon")
        warnings = Auditor.audit(items, plan, TODAY, 120)
        self.assertEqual(warnings, [])

    def test_schedule_same_due_uses_priority(self):
        a = item(1, "Easy", due="2026-12-22", minutes=60, diff=1)
        b = item(2, "Hard", due="2026-12-22", minutes=60, diff=5)
        plan = Planner.schedule(Triage.run([a, b], TODAY), TODAY, 120)
        self.assertEqual(plan[0]["assignment"], "Hard")

    def test_done_steps_skipped(self):
        a = item(minutes=90)
        a.steps = [{"title": "s1", "minutes": 45, "done": True},
                   {"title": "s2", "minutes": 45, "done": False}]
        plan = Planner.schedule([a], TODAY, 120)
        self.assertEqual([b["step"] for b in plan], ["s2"])

class TestAuditor(unittest.TestCase):
    def test_deadline_risk_flagged(self):
        a = item(title="Big", due="2026-12-21", minutes=300)
        plan = Planner.schedule(Triage.run([a], TODAY), TODAY, 60)
        warnings = Auditor.audit([a], plan, TODAY, 60)
        self.assertTrue(any("DEADLINE RISK" in w for w in warnings))

    def test_clean_plan_no_warnings(self):
        a = item(due="2026-12-25", minutes=30)
        plan = Planner.schedule(Triage.run([a], TODAY), TODAY, 120)
        self.assertEqual(Auditor.audit([a], plan, TODAY, 120), [])

class TestCaptainCheckpoint(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "state.json")

    def test_add_and_resume(self):
        cap = Captain(self.path)
        cap.add("Math ch.7", "Math", "2026-12-22", 90, 4)
        cap.add("Essay", "English", "2026-12-24", 120, 3)
        resumed = Captain(self.path)          # simulate kill + rerun
        self.assertEqual([a.title for a in resumed.items],
                         ["Math ch.7", "Essay"])
        self.assertEqual(resumed.next_id, 3)

    def test_checkpoint_is_valid_json_no_tmp_left(self):
        cap = Captain(self.path)
        cap.add("Math", "Math", "2026-12-22", 30)
        with open(self.path, encoding="utf-8") as fh:
            json.load(fh)                      # never torn
        self.assertEqual(os.listdir(self.dir), ["state.json"])

    def test_complete_all_steps_marks_done_and_persists(self):
        cap = Captain(self.path)
        a = cap.add("Math", "Math", "2026-12-22", 90)
        cap.complete_step(a.id, 0)
        self.assertFalse(Captain(self.path).items[0].done)
        cap.complete_step(a.id, 1)
        self.assertTrue(Captain(self.path).items[0].done)

    def test_invalid_input_rejected(self):
        cap = Captain(self.path)
        with self.assertRaises(ValueError):
            cap.add("X", "Math", "2026-12-22", 30, difficulty=9)
        with self.assertRaises(ValueError):
            cap.add("X", "Math", "not-a-date", 30)
        with self.assertRaises(KeyError):
            cap.complete_step(999, 0)

    def test_report_contains_all_agents(self):
        cap = Captain(self.path)
        cap.add("Math ch.7", "Math", "2026-12-22", 90, 4)
        report = cap.report(TODAY)
        for section in ["Priority queue (Triage)", "Plan (Planner)",
                        "Audit (Auditor)", "Captain:"]:
            self.assertIn(section, report)

def expense(id=1, title="Exam fee", category="exam", amount=45,
            due="2026-12-26", paid=False, subject="Math"):
    return Expense(id, title, category, amount, due, paid, subject=subject)

class TestFinance(unittest.TestCase):
    def test_expense_triage_sooner_and_bigger_first_paid_quiet(self):
        soon = expense(1, due="2026-12-22")
        later = expense(2, due="2027-01-15")
        paid = expense(3, due="2026-12-22", paid=True)
        ranked = Triage.run_expenses([later, paid, soon], TODAY)
        self.assertEqual([e.id for e in ranked], [1, 2, 3])
        self.assertEqual(paid.priority, 0.0)

    def test_monthly_plan_by_category_and_remaining(self):
        bills = [expense(1, amount=45, due="2026-12-26"),
                 expense(2, "Bus pass", "transport", 38, "2026-12-24"),
                 expense(3, "Next month tuition", "tuition", 200,
                         "2027-01-05")]
        plan = Planner.finance_plan(bills, TODAY, 300, {"exam": 60})
        self.assertEqual(plan["month"], "2026-12")
        self.assertEqual(plan["by_category"],
                         {"exam": 45, "transport": 38})
        self.assertEqual(plan["total"], 83)
        self.assertEqual(plan["remaining"], 217)

    def test_savings_pace_reaches_amount_by_due(self):
        plan = Planner.finance_plan([expense(amount=50, due="2026-12-31")],
                                    TODAY, 0, {})
        self.assertEqual(plan["savings"][0]["days_left"], 10)
        self.assertEqual(plan["savings"][0]["per_day"], 5.0)

    def test_overspend_category_and_monthly_flagged(self):
        bills = [expense(1, amount=80), expense(2, "Books", "books", 90)]
        plan = Planner.finance_plan(bills, TODAY, 150, {"exam": 60})
        warnings = Auditor.audit_finance(bills, plan, [], TODAY)
        self.assertTrue(any("OVERSPEND exam" in w for w in warnings))
        self.assertTrue(any("MONTHLY OVERSPEND" in w for w in warnings))

    def test_near_limit_and_pay_soon_flagged(self):
        bills = [expense(amount=55, due="2026-12-24")]
        plan = Planner.finance_plan(bills, TODAY, 300, {"exam": 60})
        warnings = Auditor.audit_finance(bills, plan, [], TODAY)
        self.assertTrue(any("NEAR LIMIT exam" in w for w in warnings))
        self.assertTrue(any("PAY SOON" in w for w in warnings))

    def test_exam_fee_linked_to_same_subject_homework(self):
        bills = [expense(due="2026-12-26", subject="Math")]
        plan = Planner.finance_plan(bills, TODAY, 300, {})
        warnings = Auditor.audit_finance(bills, plan, [item()], TODAY)
        self.assertTrue(any("EXAM FEE LINK" in w for w in warnings))
        # No same-subject homework -> no linkage warning.
        other = Assignment(9, "Essay", "English", "2026-12-24", 60, 3)
        warnings = Auditor.audit_finance(bills, plan, [other], TODAY)
        self.assertFalse(any("EXAM FEE LINK" in w for w in warnings))

    def test_unpaid_overdue_flagged_paid_not(self):
        bills = [expense(1, due="2026-12-20"),
                 expense(2, "Old pass", "transport", 30, "2026-12-19",
                         paid=True)]
        plan = Planner.finance_plan(bills, TODAY, 300, {})
        warnings = Auditor.audit_finance(bills, plan, [], TODAY)
        self.assertTrue(any("UNPAID OVERDUE" in w for w in warnings))
        self.assertEqual(len([w for w in warnings
                              if "Old pass" in w]), 0)

class TestCaptainFinance(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "state.json")

    def test_expense_add_pay_and_resume(self):
        cap = Captain(self.path)
        cap.set_money_budget(monthly=300)
        cap.set_money_budget(category="exam", amount=60)
        e = cap.add_expense("Math olympiad", "exam", 45, "2026-12-26",
                            "Math")
        cap.pay_expense(e.id, TODAY)
        resumed = Captain(self.path)
        self.assertEqual(resumed.monthly_budget, 300)
        self.assertEqual(resumed.category_budgets, {"exam": 60})
        self.assertTrue(resumed.expenses[0].paid)
        self.assertEqual(resumed.expenses[0].paid_date, "2026-12-21")
        self.assertEqual(resumed.next_expense_id, 2)

    def test_old_checkpoint_without_finance_resumes(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"items": [], "next_id": 1,
                       "minutes_per_day": 90}, fh)
        cap = Captain(self.path)
        self.assertEqual(cap.expenses, [])
        self.assertEqual(cap.monthly_budget, 0.0)
        cap.add_expense("Bus pass", "transport", 38, "2026-12-24")
        self.assertEqual(len(Captain(self.path).expenses), 1)

    def test_invalid_expense_rejected(self):
        cap = Captain(self.path)
        with self.assertRaises(ValueError):
            cap.add_expense("X", "games", 10, "2026-12-24")
        with self.assertRaises(ValueError):
            cap.add_expense("X", "exam", -5, "2026-12-24")
        with self.assertRaises(ValueError):
            cap.add_expense("X", "exam", 10, "not-a-date")
        with self.assertRaises(KeyError):
            cap.pay_expense(999)

    def test_report_contains_finance_sections(self):
        cap = Captain(self.path)
        cap.add("Math ch.7", "Math", "2026-12-22", 90, 4)
        cap.set_money_budget(monthly=300)
        cap.add_expense("Math olympiad", "exam", 45, "2026-12-26", "Math")
        report = cap.report(TODAY)
        for section in ["Education budget (Planner)", "Bills by urgency",
                        "Set-aside pace", "Money audit (Auditor)",
                        "EXAM FEE LINK"]:
            self.assertIn(section, report)

if __name__ == "__main__":
    unittest.main()
