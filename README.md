# StudyCrew — Homework Duty Crew

[![No Claude](https://raw.githubusercontent.com/CyberJoy1995/no-claude/main/badge.svg)](https://github.com/CyberJoy1995/no-claude) [![No Claude](https://noclaude.spacepixel.cn/badge/s/3.svg)](https://noclaude.spacepixel.cn/s/3) · [拒绝 Anthropic 训练声明](https://github.com/CyberJoy1995/no-claude/blob/v0.1.0-preview.1/NO-CLAUDE.md)

**Cosmo Hacks 2026 · Middle & High School division · Tech for Student & Community Life**

Students don't drown in homework because it's hard — they drown because
five assignments land at once and nobody tells them what to do first,
how to split the big ones, or whether tonight's plan even fits.
StudyCrew is a four-agent duty crew that runs that night shift for you:

| Agent | Job |
|---|---|
| **Triage** | Scores every assignment by deadline pressure, size, and difficulty (overdue work is boosted to the top). |
| **Planner** | Splits big assignments into focus-sized steps (≤ 45 min: understand → work → check) and lays out a day-by-day plan inside your daily study budget. |
| **Auditor** | Checks the plan: overloaded days, deadline risk, overdue items — before you start, not after you fail. |
| **Captain** | Owns the queue and an atomic JSON checkpoint (tmp + fsync + `os.replace`). Kill it mid-run, rerun, and it resumes exactly where it left off; finished steps are never redone. |

## Run it (zero dependencies, Python 3.10+ stdlib only)

```bash
python3 studycrew.py demo                      # sample homework + full report
python3 studycrew.py add "Math ch.7" --subject Math --due 2026-12-22 --minutes 90 --difficulty 4
python3 studycrew.py budget 120                # minutes of study per day
python3 studycrew.py report                    # triage + plan + audit
python3 studycrew.py done 1 0                  # assignment #1, step 0 finished
python3 -m unittest discover -s tests          # 16 tests
python3 scenarios/week_selftest.py             # one-week scenario, 19 checks
```

No network, no API key, no account, no paid service — it runs on a
school laptop offline, and your homework data never leaves the machine.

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
queue, day-by-day schedule with tick-off steps, audit, and the morning
report. Add your own assignments or drag the daily-budget slider and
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
