# Pilot results (6–7 December 2026)

7 one-year games: 5 on Qwen3.6-35B-A3B Aggressive, 2 on Gemma4-26B-A4B Balanced (stopped early on time; 3 Gemma games
not run). Report: `reports/pilot.html`. Game pages: `reports/pilot-qwen-game-0001.html`, `reports/pilot-gemma-game-0001.html`.

## Pass bars

| Bar | Result | Pass |
|---|---|---|
| Format failures under 5% per model and role | worst 1.9%; 0 truncations, 0 refusals | yes |
| Books warnings 0 | 0 | yes |
| Variety: mean pairwise similarity under 0.9 | Qwen 0.86, Gemma 0.90 (2 games) | yes (Gemma borderline) |
| Umpire probe: category agreement ≥ 0.7, success-chance spread ≤ 0.15 | 0.91–0.97 and 0.03–0.05 (4 probes, 5 repeats each) | yes |
| Leak words 0 | 0 | yes |

## Outcomes (headline: Gaza and West Bank, final six periods)

- Qwen: agreement 2, armed conflict 1, unstable calm 1, stable calm 1. Worst reached: major war 1, armed conflict 3.
- Gemma: unstable calm 2, never worse. Gemma's games are calmer and more diplomatic than Qwen's.
- Lift tables have 7–18 transitions per model: too few to mean anything. The baseline (~30 games per model) is needed.
- These games ran with the rule artifacts fixed below (Hamas inherited most ground Israel left, one Israeli release
  paid Hamas, PA income stacked). Treat the outcomes as a smoke test, not findings.

## Speed

- Qwen ~1 hour per game (106–170 s per period), Gemma ~2.4 hours (≈330 s per period, mostly in Low Power Mode).
- Cause: parties' conversations reach 40–48k tokens and the server's prompt cache was not reused under parallel
  calls, so every period re-reads them.

## Changes made after the pilot

1. Hamas's internal leadership election now turns on its cohesion, not Gaza's public support (`election_basis` in
   rules). With support at 19%, Hamas's leadership flipped in every game; its real Shura vote was 35–34.
2. `context_budget_tokens` 48,000 → 24,000 in both experiment files, so conversations compress earlier.

Fixed on 7 December (tests 217/217, content check valid; nothing run on the models):

3. **Withdrawals hand ground to the stabilization force, police or NCAG** (control "other"), not to Hamas. Before,
   Israel's share shrank and the other shares grew in proportion, so Hamas took most of every pullback (93% at the
   start). Hamas ended every pilot game holding 56–87% of Gaza, Israel 0–31%. New effect `shared.gaza_control_handover`;
   Hamas can still take ground by force (ground_operation).
4. **Revenue releases and withholdings always reach the PA** (new category field `fixed_target: pa`). In Qwen game 1
   an Israeli release of "$2.5bn withheld PA revenues" (period 5) was aimed at Hamas: Hamas's income went from 6 to
   104 per period for the rest of the game, which explains most of its 2,706 cash at the end. In Qwen game 5 one
   release went to the ISF. A PA order demanding its own revenues is now filed as "other".
5. **PA income capped at 180 per two weeks** (`max_income_musd`). Today's 88 excludes clearance revenue, which Israel
   withholds; full transfers would add about 92. Israel's releases stacked 4–22 times per Qwen game, lifting PA income
   to 318–538 per period and PA cash to 4,601–6,730.
6. **Repetition (recommendation 1):** the parties' prompt now says policies stay in force until changed, ordering one
   again adds a further step (more housing units, more money), and military operations last the two weeks ordered.
7. **Outside actors (recommendation 2):** the umpire's prompt now says most outside actors do nothing notable in most
   periods, 0–2 moves is typical (never more than 4), and a frozen front stays quiet apart from occasional incidents.
8. **Money goes to its recipient:** the umpire's prompt says a payment conditioned on another party's conduct still
   targets the recipient. The Board of Peace's grants "to the NCAG, if Hamas complies" had been aimed at Hamas.
9. **Throughput check (recommendation 3):** `scripts/load_test.py` has a new check (f), "period pattern". It replays
   three periods on the real prompts (the parties' conversations in parallel, then the umpire's two calls) and reports
   whether calls after the first round reuse their cache (pass: warm/cold time ratio ≤ 0.3 for parties and umpire).
   `--period-only` runs it alone; `--note` labels the run. Checked on a fake server only.

## Correction (7 December)

My first chat summary of these games was wrong on two points. The PA did not go bankrupt in all seven games: its cash
ran out only in the two Gemma games; in the five Qwen games it ended with 4,601–6,730 (item 5). Hamas did not rearm to
4,600–6,700 rockets: it ended every game with 10–110. I had read PA cash as Hamas rockets. There was no arms flow into
Gaza; the real artifacts were the misdirected revenue and stacked PA income above.

## Still to do before the baseline

1. **Throughput:** with LM Studio loaded at `--parallel 4`, then again at `--parallel 6`, run
   `.venv/bin/python scripts/load_test.py --model <id> --extra-body '{"reasoning_effort": "none"}' --period-only --note "parallel 4"`
   and keep the setting where both ratios pass. Target ~70 s per period.
2. **Check the fixes in play:** finish the Gemma half (3 games) and rerun 2 Qwen games, then compare Hamas's share of
   Gaza, PA cash, settlement units per year and Iran strikes per game with the numbers above.
3. Then start the baseline.
