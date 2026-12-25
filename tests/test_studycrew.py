import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from studycrew import Assignment, Auditor, Captain, Planner, Triage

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

if __name__ == "__main__":
    unittest.main()
