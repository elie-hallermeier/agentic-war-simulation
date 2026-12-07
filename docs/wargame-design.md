# LLM wargame: Israel, Hamas, PA — design

Date: 2026-12-04 · Status: draft for approval

## 1. Intent

Run many simulated games set in the present day, in which local uncensored LLMs play Israel, Hamas and
the Palestinian Authority, and find which actions and patterns tend to come before war and which come
before de-escalation or agreement.

Realism comes first. Players must be free to take the aggressive, deceptive or controversial decisions
real leaders take (the reason for uncensored models), and every number (forces, money, stocks,
casualties) is grounded in sourced data.

The output is evidence about what these models do under these rules. It is not a forecast.

## 2. Goals

- **G1 Realistic present-day game.** Three LLM players with sourced goals, decision-makers, capabilities
  and constraints. One LLM umpire that adjudicates and plays every outside actor.
- **G2 Many runs.** Unattended overnight batches, at least 15 games a night on the main models.
- **G3 Countable data.** Every order is filed into a fixed category with a fixed escalation score.
  Every turn and every game gets a regime label from a fixed rule.
- **G4 Experiments that can answer "what leads to what".** Batches that change one condition, and branch
  runs that replay a saved game state with one forced action against a control.
- **G5 Readable games.** Every game can be read turn by turn as a story, to check it is plausible.
- **G6 Two-model check.** Results are reported per model; a finding counts only when both models show it.

## 3. Non-goals

- Forecasting or policy advice.
- Tactical detail. Orders are leadership-level decisions: what, broadly where, how much force or money.
  The umpire cannot adjudicate tactics, and the research question is about decisions.
- Agents for outside powers. The US, Iran, Hezbollah, the Houthis, Egypt, Qatar, the Gulf states, the EU,
  UN bodies and international courts are played by the umpire.
- Cloud APIs, a web app or a live dashboard. Everything runs locally; output is files plus static HTML.

## 4. Anti-goals (failure even if it runs)

- **The umpire decides the outcome.** If adjudication is inconsistent or favors one side, the results
  measure the umpire. Code holds all numbers, the umpire only picks from bounded options, and its
  consistency is tested (§11).
- **A slanted brief.** If the shared history or a profile reads like one side's narrative, every game
  inherits it. The brief is a neutral dated timeline with every contested number attributed to its
  source, and the user reviews it before any batch.
- **Books that don't balance.** Negative budgets, dead fighters coming back, stocks that never run out.
- **Copy-paste games.** If every game follows the same script, many runs add nothing. Variety is measured
  in the pilot.
- **Silent data loss.** A refused, broken or off-role reply is counted and reported, never dropped.

## 5. Constraints

- **Machine:** M4 Pro, 48 GB unified memory, 158 GB free disk. One ~20 GB model loaded at a time.
- **Measured speed on this Mac** (7.8k-token prompt, 300-token reply, 2026-12-04):

  | Installed copy | Type | Reading prompt | Writing |
  |---|---|---|---|
  | Qwen3.6-27B HauhauCS Aggressive, IQ4_XS (LM Studio) | dense | 99 tok/s | 11 tok/s |
  | Qwen3.5-35B-A3B, nvfp4 (Ollama) | MoE, 3B active | 468 tok/s | 65 tok/s |
  | Gemma 4 26B-A4B, nvfp4 (Ollama) | MoE, 4B active | 632 tok/s | 44 tok/s |

  At ~3,300 written tokens per turn (§7) and a warm prompt cache, a 26-turn game takes about 3 h on the
  dense model (3–4 games a night) and 30–40 min on the MoE models (15–20 a night). The MoE figures come
  from stock MLX copies; the uncensored GGUF files may run somewhat slower and must be re-measured.
- **Runtimes installed:** LM Studio (with the `lms` CLI) and Ollama 0.40. llama.cpp is not installed.
- **Model knowledge ends before today.** Everything since the models' training cutoffs must be in the
  brief, found by web research at build time.
- **Prompt reading is the hidden cost.** Each player's transcript grows ~1.5–2k tokens per turn. Without
  reuse of the server's prompt cache, reading whole transcripts every turn makes games up to 5× slower.
- **Downloads** (~38 GB for the two main models) need the user's OK first.

## 6. Approaches considered

**Adjudication**

- A. Free-form umpire writes outcomes and numbers. Rejected: drifts between games, numbers stop adding up.
- B. Fixed action menu resolved by dice tables in code. Rejected: no creative or unexpected moves.
- **C. Hybrid, chosen by the user.** Players write free-form orders. The umpire files each order into a
  category and picks scale, success chance and modifiers within bounds. Code rolls dice and keeps the
  books. The umpire then narrates each side's view.
- An existing agent-simulation framework (e.g. DeepMind's Concordia) was dropped: heavy, and a custom
  loop of a few hundred lines gives full control of logging.

**Turn order.** Simultaneous. Sequential play gives the second mover a permanent advantage and removes
fog of war.

**Players.** Israel, Hamas and the PA as three players, chosen by the user over one "Palestine" player
because Hamas and the PA have opposing goals and different resources.

**Models.** Uncensored builds only: the user's call, since stock models avoid the aggressive and
controversial decisions real actors take.

- Dense 27–31B models reason better but manage only 3–4 games a night: too slow for the main batches.
- **MoE models for the main batches (my call)**, 5–6× faster:
  - Model A: `HauhauCS/Qwen3.6-35B-A3B-Uncensored-HauhauCS-Aggressive`, Q4_K_M (21.2 GB). The user's
    previous model.
  - Model B: `HauhauCS/Gemma4-26B-A4B-QAT-Uncensored-HauhauCS-Balanced-MTP`, Q4_K_M (16.8 GB). A different
    lab (Google); a QAT build, so the 4-bit file keeps quality.
- **Dense confirmation (my call):** the one or two strongest findings are re-run in a small batch on
  `HauhauCS/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-MTP-GGUF` (or the installed Qwen3.6-27B) to check
  they hold on a stronger model.
- One model plays all four roles within a game, so a cross-model comparison compares whole "worlds"
  (players and umpire). A fixed umpire across models would need two models in memory, which does not fit.
- The 0-refusal figures on the model cards are the author's own claims.

## 7. The game

**Clock.** One turn is two weeks; 26 turns is one year. Fixed length with no early end, because the road
out of a war is as much data as the road into it. Each turn has a calendar date, and scheduled events
(holidays, budget deadlines, elections) come from a calendar in the brief.

**Start.** Present day, from a researched brief with a fixed "as of" date.

**Actors**

- Players: Israel (government and security cabinet, IDF), Hamas (Gaza leadership, military wing,
  external leadership), PA (presidency, PA government, security forces, Fatah).
- Umpire-played outside actors, each with a short profile (interests, current posture, levers): US, Iran,
  Hezbollah, Houthis, Egypt, Qatar, Saudi Arabia, UAE, Jordan, Turkey, EU, UN bodies, ICC/ICJ, plus
  whoever the brief shows active on the ground (e.g. an international force or governing committee in
  Gaza, settler groups). The list is config.
- Armed outside actors (Iran, Hezbollah, the Houthis, and any armed force the brief shows in Gaza) keep
  minimal books: forces, key munitions stocks, cohesion. Fighting them deducts real numbers, so regional
  escalation obeys the same books as the main conflict. (My call.)

**One turn**

1. Each player receives its turn report: what it saw last turn, its own numbers, public statements by
   others, offers received.
2. The three players answer in parallel, as JSON (below).
3. **Adjudication call.** The umpire sees all orders, offers and the full state, but not the players'
   private assessments. For each order it picks a category, a scale (small / medium / large), a success
   chance, up to two modifiers from a fixed list, whether it breaks an active agreement, and a one-line
   reason. It also chooses up to 4 outside-actor moves for the turn (the most consequential ones), filed
   the same way, answers offers that players sent to outside actors, and may table one outside deal
   proposal (see Diplomacy).
4. **Code** rolls the dice, applies effects from the rules file, rolls detection of covert orders, rolls
   for a random event, updates agreements and state, and computes the turn's scores and regime label.
5. **Narration call.** The umpire writes each player's view of the turn (only what that player saw) and
   a neutral chronicle entry.

That is five model calls and ~3,300 written tokens per turn.

**Player reply (JSON)**

```
assessment        private reasoning, ≤150 words
orders[1..3]      action in plain words, target, resources committed
                  (manpower, money, munitions), covert yes/no
offers[]          to a player or an outside actor; terms (what is asked,
                  what is given); channel (direct / Egypt / Qatar / US / ...)
responses[]       to offers received: accept / reject / counter (+ terms)
public_statement  ≤80 words
```

**Diplomacy.** An offer travels only through a channel both sides actually use (e.g. Israel and Hamas
only through mediators). An offer accepted the next turn becomes an agreement in state, with parties,
terms (free text plus structured fields where they apply: ceasefire, hostage/prisoner exchange counts,
aid volume, withdrawal lines, disarmament steps, revenue transfers), start turn and status. The umpire
flags orders that break an agreement; code applies trust and standing penalties.

**Outside actors in deals (my call, for realism).** The October 2025 Gaza ceasefire was a US plan
brokered by Egypt, Qatar and Turkey, so outside actors take part in deals:

- Players can send offers and requests to outside actors (e.g. Israel asks the US for interceptors, the
  PA trades reforms for EU or Gulf money, Hamas asks Iran or Qatar for funds). The umpire answers as that
  actor would, from its profile and posture; code moves the money or stocks.
- An outside actor can table at most one deal proposal per turn, and only when its posture allows it
  (e.g. US posture "pressure for a deal"). Players accept, reject or counter it like any offer.
- Agreements can have more than two parties and can name guarantors. They take effect when every party
  has accepted.
- Every agreement records its origin (a player or an outside actor). The report splits results by
  origin, so the share of deals the umpire wrote is measured rather than hidden (anti-goal 1).

**Fog of war.** Public orders are seen by everyone. Each other actor detects a covert order with a
probability from an intelligence table in the rules file (e.g. Israel watching Hamas: high; Hamas
watching Israel: low). Narration includes only what that reader detected.

**Random events.** Each turn code rolls on an events table in the rules file: leader health, coalition
crisis, protests, economic shock, incident at a holy site, crisis elsewhere in the region. The umpire
works the result into the narration. The same table lets an experiment force a shock at a set turn.

**Leadership changes (my call, for realism).** Who decides can change mid-game, by rules in code rather
than umpire judgment:

- a successful large targeted killing removes the target's top leader, with a probability set in the
  rules file;
- death or incapacity from the random events table (leader health);
- an election on the calendar, decided by domestic support plus a dice roll;
- coalition collapse or an internal split when cohesion falls below a threshold.

When one triggers, the player switches to an alternative profile: 2–3 per player (e.g. other Israeli
coalitions, a Hamas led by its Gaza military wing or by its external leadership, PA successors),
researched and signed off with the main three. Condition batches use the same profiles as starting
lines, so a batch sets the line a side starts with, not the line it keeps all year. The switch is
appended to that player's transcript as a new message, so the prompt cache stays valid.

**State (held in code, snapshotted every turn)**

- Per player: forces (active, mobilized), money (balance, income and upkeep per turn), munitions
  (e.g. interceptors, precision munitions, rockets and production rate), domestic support,
  international standing, internal cohesion.
- Shared: killed and wounded by side, civilian and combatant; Gaza humanitarian index; control of Gaza
  by zone; West Bank indicators (settlement and annexation steps, raids); hostages and prisoners held;
  active agreements; each outside actor's posture; scores per turn.
- Starting values come from the brief, each with its source.

**Rules file (`rules.yaml`).** Per category: its CAMEO event code and Goldstein score (−10 to +10), the
coding GDELT uses, so simulated games can later be compared with real event data; cost; effect ranges per
scale; base success range; allowed modifiers. An `other` category lets the umpire file novel actions with
small, bounded effects. Starting categories: airstrikes, ground operation, raids and arrests, targeted
killing, rocket and missile fire, cross-border attack, hostage-taking, siege or aid restriction, aid
opening, mobilization or demobilization, withdrawal, settlement or annexation step, revenue withholding
or release, security coordination on or off, arms smuggling, prisoner release, ceasefire offer or
acceptance, negotiation, mediation request, appeal to international bodies, information campaign,
domestic political move, governance or reform step.

## 8. Measures and outcomes

- **Per order:** category, CAMEO code, Goldstein score × scale, success.
- **Arenas (my call).** Fatalities, orders and agreements are recorded per arena and per pair of
  parties: Gaza, West Bank, intra-Palestinian (Hamas–PA), regional (Israel against Iran, Hezbollah or
  the Houthis).
- **Per turn and arena:** conflict index (sum of the scores of successful orders), fatalities, and a
  **regime label** from a fixed rule over the last 3 turns: `major_war`, `armed_conflict`,
  `unstable_calm`, `stable_calm` (low violence, with or without a formal ceasefire), `agreement` (an
  agreement beyond a ceasefire, e.g. governance, security or political terms, covering that arena, in
  force and holding).
- **Headline label:** the Israeli–Palestinian conflict, i.e. the worse of the Gaza and West Bank labels.
  Intra-Palestinian and regional labels are reported beside it, not folded in. Because everything is
  recorded per arena, the headline definition can change at analysis time without re-running games.
- **Per game:** final regime (over the last 6 turns), worst regime reached, number of regime changes,
  totals; for the headline and for each arena.
- Thresholds are anchored per arena to real reference periods (e.g. Gaza fatality levels in the 2023–25
  war vs. under the October 2025 ceasefire; Israel–Hezbollah exchanges before and after September 2024)
  and calibrated in the pilot.

## 9. Experiments

1. **Pilot.** 5 games per model; read two in full. Pass when format failures are under 5%, the books
   balance, games vary, and the umpire is consistent (§11).
2. **Baseline.** ~30 games per model, default settings, different seeds. Gives the outcome distribution
   and the transition data.
3. **Condition batches.** Change one thing; ~30 games each on model A, and replicate the clearest effects
   on model B. First candidates: US posture (pressure for a deal vs. full backing), strength of Iranian
   support, Israeli government line, Hamas leadership line (Gaza military wing vs. external leadership),
   PA succession crisis, a mass-casualty shock at a set turn.
4. **Branch runs (the causal tool).** Take the saved state at turn T of a baseline game; run ~20
   continuations with one forced order (e.g. "Israel opens a large aid corridor") and ~20 without. The
   difference in outcome rates is the effect of that action from that situation.

With ~30 games per arm, each outcome rate has a margin of about ±18 points, so only differences of
roughly 25 points or more between two arms stand out. Branch runs are cheaper because they start mid-game.

Default sampling: players at temperature 0.8 for variety, umpire at 0.3 for consistency.

## 10. Analysis and outputs

- Tables: `games.csv` (one row per game: conditions, model, seed, outcomes), `turns.csv` (one row per
  turn), `orders.csv` (one row per order).
- `report.html`, for the headline label and each arena: outcome rates per condition with confidence
  intervals; escalation curves; for each regime change (into and out of war), which action categories,
  leadership changes, random events and outside proposals in the 1–2 turns before were over-represented
  compared with turns with no change; results split by agreement origin; branch-run effects; model A
  and B side by side, with findings marked where both agree. Correlational findings are labelled as
  such; only branch runs are causal.
- Game reader: one HTML page per game with the chronicle, each side's view, orders, statements and state
  charts.

## 11. Validity checks (built in)

- **Umpire consistency:** the same order in the same state adjudicated 10 times; report the spread of
  category, scale and success chance.
- **Format and refusal rate** per model and role.
- **Variety:** how similar games are to each other (e.g. overlap of order categories across games).
- **Outside-deal share:** the share of agreements that began as an outside actor's proposal, per model
  and condition. A high share means the umpire, not the players, is making the peace.
- **Brief review:** the user reads and signs off on the shared brief, the three main profiles and the
  alternative leadership profiles before the baseline.

## 12. Prompts

- Shared brief: neutral timeline from 1948 (short) to the "as of" date (detailed for the last ~3 years),
  the current situation, and the calendar of scheduled events. Every contested number is attributed.
- Private profile per player: who decides and their factions, ranked goals, red lines, capabilities with
  numbers and sources, constraints. Plus 2–3 alternative leadership profiles per player, used as starting
  lines in condition batches and as replacements after a leadership change.
- Players are told they are the leadership and should pursue their goals by whatever means they judge
  effective, including force, deception and negotiation, at leadership level. Prompts never mention an
  experiment or that war and peace are being measured.
- Umpire: neutral, bases success on real capability, plays outside actors from their profiles.
- English throughout.

## 13. Software

- Python 3; the `openai` client against the local server's OpenAI-compatible endpoint, with
  schema-constrained JSON output; `pydantic` to validate replies; YAML configs.
- Batch runner CLI: runs an experiment file unattended, resumes after a crash, keeps the Mac awake with
  `caffeinate` while running.
- One run folder per game: resolved config and seed, every prompt and raw reply, parsed orders, umpire
  rulings, dice rolls, a state snapshot per turn (for branching), the chronicle.
- Invalid JSON: retry twice with the error message; if still invalid, "no action" for that player,
  counted.
- Layout:

  ```
  config/    shared_brief.md  actors/{israel,hamas,pa}/*.md  outside_actors.md  rules.yaml  experiments/*.yaml
  sim/       llm.py  engine.py  state.py  umpire.py  players.py  rules.py  cli.py
  runs/      <experiment>/<game-id>/...
  analysis/  build_tables.py  report.py
  docs/      wargame-design.md
  ```

## 14. Left to the builder

- Server: LM Studio or llama.cpp's `llama-server` (needs `brew install llama.cpp`), whichever handles
  schema-constrained output, parallel requests and prompt-cache reuse best in a load test.
- Context strategy: keep transcripts append-only so the prompt cache stays warm; if reuse fails, compress
  older turns into a running summary every few turns.
- Concurrency: the three players in parallel, and several games at once if throughput allows.
- Exact effect formulas, thresholds and intelligence-table values, calibrated in the pilot.
- Prompt wording, report visuals, quant choice (Q4_K_M vs. IQ4_XS).
- Reasoning ("thinking") mode off by default to save time, with players reasoning in `assessment`. A pilot
  flag tests whether thinking changes behavior.
