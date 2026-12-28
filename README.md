# StudyCrew — Homework + Education Budget Duty Crew

**Cosmo Hacks 2026 · Middle & High School division · Tech for Student & Community Life**

Students don't drown in homework because it's hard — they drown because
five assignments land at once and nobody tells them what to do first,
how to split the big ones, or whether tonight's plan even fits.
StudyCrew is a four-agent duty crew that runs that night shift for you.
It also plans the money side of school: tuition, books, transport, exam
fees and supplies, by category, against a monthly budget — because a
missed exam-registration fee can lock you out of the very exam you are
studying for:

| Agent | Job |
|---|---|
| **Triage** | Scores every assignment by deadline pressure, size, and difficulty, and every unpaid education bill by due-date pressure and size (overdue jumps to the top). |
| **Planner** | Splits big assignments into focus-sized steps (≤ 45 min: understand → work → check), lays out a day-by-day plan inside your daily study budget, and turns upcoming education costs into a monthly category plan with a set-aside-per-day savings pace for each bill. |
| **Auditor** | Checks both plans: overloaded days, deadline risk, category/monthly budget overspend (and near-limit warnings at 90%), unpaid fees due within 7 days, and exam fees cross-checked against same-subject homework on the study plan — before you start, not after you fail. |
| **Captain** | Owns the queue, the money ledger, and an atomic JSON checkpoint (tmp + fsync + `os.replace`). Kill it mid-run, rerun, and it resumes exactly where it left off; finished steps are never redone, paid bills stay paid. |

## Run it (zero dependencies, Python 3.10+ stdlib only)

```bash
python3 studycrew.py demo                      # sample homework + full report
python3 studycrew.py add "Math ch.7" --subject Math --due 2026-12-22 --minutes 90 --difficulty 4
python3 studycrew.py budget 120                # minutes of study per day
python3 studycrew.py report                    # triage + plan + audit
python3 studycrew.py done 1 0                  # assignment #1, step 0 finished
python3 studycrew.py money-budget --monthly 300
python3 studycrew.py money-budget --category exam --amount 60
python3 studycrew.py expense "Math olympiad registration" --category exam --amount 45 --due 2027-01-02 --subject Math
python3 studycrew.py pay 1                     # expense #1 paid
python3 -m unittest discover -s tests          # 27 tests
python3 scenarios/week_selftest.py             # one-week scenario, 19 checks
```

No network, no API key, no account, no paid service — it runs on a
school laptop offline, and your homework and money data never leave the
machine.

## Education-budget planning (GradBuddy track fit)

GradBuddy asks for tools that help students plan education spending.
StudyCrew's finance module is built for exactly that, with no API
required (offline by design, so it works for students without cards or
accounts):

- **Categories students actually pay:** tuition, books, transport,
  exam fees, supplies, other — each with its own optional monthly cap.
- **Monthly plan:** everything due this month totalled per category
  against the caps and the overall monthly budget, with remaining
  headroom shown before you commit to a new cost.
- **Overspend early warning:** Auditor flags category overspend,
  near-limit (≥ 90% of cap), monthly overspend, unpaid overdue bills,
  and anything due within 7 days.
- **Set-aside pace:** every unpaid bill gets a save-$X-per-day pace
  that reaches the full amount by its due date — a $45 exam fee in
  5 days becomes "$9.00/day", not a surprise.
- **Homework linkage:** an unpaid exam fee linked to a subject is
  cross-checked against that subject's assignments on the study plan,
  so the crew warns you to pay the registration fee for the exam you
  are actively preparing for.

## Disclosure (Cosmo Hacks rules)

- **AI tools used:** Muse (Anthropic) assisted with coding and writing
  this README/demo script. I directed the design, reviewed every agent's
  logic, and can explain the scoring, scheduling, and checkpoint code.
- **Prior work:** The four-agent architecture (triage / worker / auditor /
  captain with an atomic checkpoint) is inspired by my earlier
  "nightcrew" project from the Night Shift hackathon. **All StudyCrew
  code was written new during the Cosmo Hacks build window
  (from 2026-12-20)** for a different problem (student homework planning);
  no nightcrew code was copied.
- **Built during the build window:** `studycrew.py`, tests, and docs in
  this repo.

## Web demo

Open `demo.html` in any browser — a single self-contained file (no
network, no build step) running the same engine in JavaScript: priority
queue, day-by-day schedule with tick-off steps, audit, the education-
budget panel (category plan, bill triage, set-aside pace, money audit),
and the morning report. Add your own assignments and expenses, tick
bills paid, or drag the daily-study / monthly-money budget sliders and
the crew replans instantly. A realistic 14-assignment week is seeded;
`scenarios/week_selftest.py` runs that same week through the Python
engine end to end (intake → triage → plan → audit → report → finish
day 1 → checkpoint resume → next-morning report) with 19 asserted
checks, evidence in `scenarios/WEEK_SELFTEST.md`.

## Roadmap

- ~~Web UI on top of the same engine~~ (done: `demo.html`)
- Optional LLM step-splitting (bring your own key; mock/offline stays default)
- Class/community mode: shared deadline board for a study group

## License

MITNC-1.0 (MIT + NO CLAUDE) — see `LICENSE`.
