# StudyCrew demo script (2–3 min, Cosmo Hacks)

> ⚠️ **First spoken line is mandatory** — judges require the division
> stated at the start of the video or the entry is not prize-eligible.

## 0:00–0:15 — Opening (face or voice-over, say it verbatim)

"Hi, I'm zhonglike, solo, **Middle and High School division**.
This is StudyCrew — a four-agent homework duty crew for students."

## 0:15–0:40 — The problem

Show a messy pile: five assignments, different deadlines.
"Five assignments land at once. Which first? How big is each one
really? Does tonight even fit? Students guess — and guess wrong."

## 0:40–1:30 — Live run

Terminal, real commands, no cuts that hide output:

```bash
python3 studycrew.py demo
```

Narrate the report top to bottom:
- **Triage** ranked Math first (due tomorrow, hard), vocabulary second
  (due today) — "deadline pressure, size, difficulty, one score."
- **Planner** split the 120-minute essay into three 40-minute steps
  and spread everything across three days inside a 120-minute budget.
- **Auditor** says the plan fits — then add one huge assignment due
  tomorrow and rerun `report` to show the DEADLINE RISK warning live.

## 1:30–2:00 — Pull the plug (checkpoint resume)

```bash
python3 studycrew.py add "Math ch.7" --subject Math --due <tomorrow> --minutes 90
python3 studycrew.py done 1 0
# kill the terminal / close it, reopen
python3 studycrew.py report
```

"Captain checkpoints atomically after every change. Kill it, rerun —
finished steps stay finished, nothing is redone."

## 2:00–2:30 — Close

"Pure Python standard library. No account, no API key, works offline
on a school laptop, homework data never leaves the machine.
14 unit tests pass. StudyCrew: the night shift, for homework.
Thanks for watching — Middle and High School division."

## Recording checklist

- [ ] Division spoken in the first 15 seconds (mandatory)
- [ ] Real terminal output, readable font size
- [ ] Total length 2:00–3:00
- [ ] Upload public/unlisted link judges can open (YouTube/Loom)
- [ ] Devpost page: division + country filled, AI disclosure pasted
