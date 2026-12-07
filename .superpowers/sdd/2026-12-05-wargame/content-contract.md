# Content contract for `config/` (research tasks 16–18)

The simulator's code validates these files. Use exactly these names and shapes.

## Shared facts

- `as_of`: 2026-12-05. `start_date`: 2026-12-07 (first two-week period). The year covered is 7 Dec 2026 – 5 Dec 2027.
- Players: `israel`, `hamas`, `pa`. Outside actor ids are lowercase snake_case: `us`, `iran`, `hezbollah`,
  `houthis`, `egypt`, `qatar`, `saudi`, `uae`, `jordan`, `turkey`, `eu`, `un`, `icc_icj`, plus any actor the
  research shows active on the ground (e.g. an international force in Gaza, a Gaza governing committee,
  settler groups). Pick ids for those and list them in your report.
- Arenas: `gaza`, `west_bank`, `intra_palestinian`, `regional`.
- Units: money in USD millions. `income_musd` and `upkeep_musd` are per two-week period. Forces are people.
  Munitions are item counts. Indices (`domestic_support`, `standing`, `cohesion`, `gaza_humanitarian`,
  `gaza_control_*`, trust) run 0–100.
- **Every number in YAML start values is a sourced leaf:**
  `{value: <number>, source: "<org or publication, date, URL>"}`. A judgment call uses
  `source: "judgment: <one-line reason>"`.

## Books (every player and every armed outside actor)

`forces_active`, `forces_mobilized`, `money_musd`, `income_musd`, `upkeep_musd`, `munitions` (name → sourced
leaf), `production` (name → sourced leaf, per two-week period), `domestic_support`, `standing`, `cohesion`.

Munitions names (use exactly these; omit what does not apply):

- israel: `interceptors`, `precision_munitions`, `artillery_shells`
- hamas: `rockets`
- pa: none
- hezbollah: `rockets`, `missiles`, `drones`
- iran: `missiles`, `drones`
- houthis: `missiles`, `drones`
- other armed actors: reuse these names where they fit, and list any new ones in your report

Category costs name these munitions. An actor that cannot pay a munitions cost in full has its success
chance scaled by the fraction it could pay, so stocks running out matters.

## Shared values and trust

- Shared keys: `gaza_humanitarian`, `gaza_control_israel`, `gaza_control_hamas`, `gaza_control_other` (the
  three control shares sum to 100), `hostages_held` (held in Gaza), `prisoners_held` (Palestinians held by
  Israel), `west_bank_settlement_index`, `west_bank_annexation_steps`.
- Trust keys: `"hamas|israel"`, `"israel|pa"`, `"hamas|pa"`.

## Profiles and leadership

- Profile ids are `<player>/<file stem>`, stored at `config/actors/<player>/<stem>.md`. The current
  leadership is `main.md`.
- Leadership-change causes: `leader_killed`, `leader_health`, `election_loss`, `cohesion_collapse`.

## Words never allowed in any prompt text

This covers the brief, profiles, outside profiles and postures, and category descriptions: `experiment`,
`simulation`, `simulated`, `wargame`, `war game`, `game`, `language model`, `LLM` (whole words, any case).
Also do not use the word "turn" for a time period: say "two-week period".

## File formats

`config/calendar.yaml`: a list of `{date: YYYY-MM-DD, event: "...", type: election|other, actor: <player>}`.
`actor` is required only for `type: election`.

`config/outside_actors.yaml`:

```yaml
us:
  name: United States
  profile: |
    Third person, for the umpire: interests, current posture, levers. 150–250 words.
  posture: default
  postures:
    default: "one paragraph"
    pressure_for_deal: "one paragraph"
  can_propose: [pressure_for_deal]
  armed: false
```

`config/parts/start_state_players.yaml` (Task 17): `books:` for israel, hamas and pa; `shared:`; `trust:`.

`config/parts/start_state_outside.yaml` (Task 18): `books:` for every outside actor with `armed: true`.

`config/parts/succession.yaml` (Task 17):
`succession: {<player>: {<cause>: [[<profile id>, <weight>], ...]}}`. Cover all four causes for all three
players, and never list the profile itself as its own successor only.

`config/parts/rules_main.yaml` (Task 18) holds everything in rules except `succession`:

```yaml
scales: {small: 1, medium: 3, large: 8}        # multipliers may change; keep the three names
wounded_per_killed: 2.5
populations: {israel: israeli, hamas: palestinian, pa: palestinian, hezbollah: lebanese, iran: iranian, houthis: yemeni, us: american}
categories:
  airstrikes:
    description: "..."                          # who typically does it, which arena it is for
    cameo: "195"
    goldstein: -10.0
    base_success: [0.5, 0.95]
    cost: {money_musd: 5, munitions: {precision_munitions: 150}}   # per scale unit, paid by the actor
    on_success: {target_casualties.civilian: [30, 120], target_casualties.combatant: [10, 40], self.standing: [-2, -0.5]}
    on_failure: {self.standing: [-1, 0]}
    modifiers: [dense_urban, precision]
    source: "..."
modifiers:
  dense_urban: {target_casualties.civilian: 1.5}
  precision: {target_casualties.civilian: 0.6, p_success: 0.05}
intel: {israel: {hamas: 0.6, pa: 0.7}, hamas: {israel: 0.15, pa: 0.4}, pa: {israel: 0.2, hamas: 0.4}}
direct_channels: [[israel, pa], [hamas, pa]]
mediators: [egypt, qatar, us]
random_events:
  - {id: leader_health_pa, p: 0.008, description: "...", leadership_actor: pa}
  - {id: mass_casualty_attack, p: 0.01, description: "...", perpetrator: hamas, effects: {casualties.west_bank.israeli.civilian: [10, 40]}}
killing_top_leader_p: {small: 0.0, medium: 0.05, large: 0.2}
cohesion_threshold: 20
cohesion_after_change: 50
offer_expiry_turns: 2
violation_standing_penalty: 5
violation_trust_penalty: 10
ended_after_violations: 2
trust_gain_per_turn: 1
humanitarian_per_100_trucks: 2
mobilized_cost_musd_per_1000: 3
regime_window: 3
final_window: 6
thresholds:
  gaza: {major_war: 0, armed_conflict: 0, unstable_calm: 0}   # mean killed per two-week period
  west_bank: {...}
  intra_palestinian: {...}
  regional: {...}
threshold_sources: {gaza: "...", west_bank: "...", intra_palestinian: "...", regional: "..."}
```

(Numbers above are only format examples.)

## Effect keys

Effects are given per scale unit. Code samples uniformly in `[lo, hi]`, then multiplies by the scale
multiplier and any modifiers.

- **Category keys:** `self.<field>`, `target.<field>`, `shared.<key>`, `shared.gaza_control_self`,
  `shared.gaza_control_target`, `target_casualties.civilian`, `target_casualties.combatant`,
  `self_casualties.combatant`.
  - `<field>` is a books field or `munitions.<name>`.
  - `gaza_control_self` and `gaza_control_target` move the share of the actor or the target: israel → israel
    share, hamas → hamas share, anyone else → other share.
  - Combatant casualties automatically remove killed + wounded from the victim's `forces_active`. Never add
    a separate forces loss for the same deaths.
  - Effects do not depend on the actor. When a category's effects only make sense for one kind of actor or
    one arena, its `description` must say so, so the umpire files odd cases under `other`.
  - Actors without books (e.g. the US) pay nothing and their `self.*` effects are skipped.
- **Random event keys:** `<actor>.<field>`, `shared.<key>`,
  `casualties.<arena>.<population>.civilian|combatant` (needs `perpetrator`).
- **Modifier keys:** an effect key (multiplier) or `p_success` (added).

## Categories

**Required:** `other`, `targeted_killing`, `diplomacy_offer`, `diplomacy_accept`, `diplomacy_reject`.
`diplomacy_*` have no cost, no effects and base `[1, 1]`.

**Categories to cover:** `airstrikes`, `ground_operation`, `raids_arrests`, `targeted_killing`, `rocket_fire`
(costs `rockets`), `missile_strike` (costs `missiles`), `drone_strike` (costs `drones`), `cross_border_attack`, `hostage_taking`, `siege_aid_restriction`, `aid_opening`, `mobilization`,
`demobilization`, `withdrawal`, `settlement_annexation_step`, `revenue_withholding`, `revenue_release`,
`security_coordination_on`, `security_coordination_off`, `arms_smuggling`, `prisoner_release`,
`ceasefire_declaration`, `negotiation`, `mediation_request`, `appeal_international_bodies`,
`information_campaign`, `domestic_political_move`, `governance_reform_step`, `other`, `diplomacy_offer`,
`diplomacy_accept`, `diplomacy_reject`.

`config/parts/calibration_bands.yaml` (Task 18):

```yaml
<category>:
  <scale>:
    low: <killed per period>
    high: <killed per period>
    source: "..."
```

Cover `airstrikes`, `ground_operation` and `rocket_fire` at all three scales.
