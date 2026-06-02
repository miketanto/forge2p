# Making Instant/Priority Timing a Learnable Decision in forge2p

_Last updated: 2026-06-02_

> **Next-phase framing:** the contextual "who's-the-beatdown" intuition curriculum +
> transfer-evaluation framework (the direction this work is heading) lives in
> [`INTUITION_FRAMEWORK.md`](INTUITION_FRAMEWORK.md) — the Stage-2/3 curriculum, the
> conditional intuition metrics (M-A..M-E), and the L1–L5 transfer ladder.

This is THE research-pushing step because forge2p already has a working two-sided priority core (verified: off-turn instant casting, true LIFO response, env-surfaced cast-vs-pass, and a combat trick that flips the fight end-to-end), so the project can move from "we have a full-rules engine" to the distinctive empirical claim "an agent demonstrably *learns to time* instants where a main-phase-only ablation cannot." The single biggest dependency uncovered by verification is **not** the engine: it is the **decision-point auto-pass gate in the env** — without it, opening instant windows re-creates and *worsens* the ~770 forced-pass firehose (verified: adding an instant grows episodes from ~709 to ~1064 raw steps), drowning the timing signal. The first prerequisite step is therefore that gate, not any stack/priority change.

## What the engine actually supports today

Verified empirically against the live engine (`_stack_abilities_enabled=False`, the default), no engine edits required for the burn-timing and combat-trick axes:

- **Off-turn instant cast on a true LIFO stack works.** `_can_cast_card` (`game.py:817-818`) short-circuits `True` for Instant/FLASH *before* the active-player gate (`game.py:820`). Verified: P0 casts bolt@P1 (stack=1), P0 passes (P1 gets a true response window), P1 responds, top resolves first → P0 to 17 before P1 to 17.
- **`SequentialForge2PEnv` surfaces cast-vs-pass to the non-active player (NAP).** `_mask_neutral` (`sequential_env.py:~800`) offers the instant's hand slot to the NAP both with a spell on the stack and as defender in DECLARE_BLOCKERS. A NAP holding a *Sorcery* gets only `['PASS(53)']`. **There is no env gate to remove; the only content blocker is the deck.**
- **A combat trick flips the outcome end-to-end through the slot API.** A `TemporaryEffect(+3/+3)` "Combat Trick" cast at the pre-CONFIRM blocks-pending window resolves before COMBAT_DAMAGE and changes who lives/dies (verified `atk_alive=False blk_alive=True` vs control `(True,False)`); the buff expires at cleanup.
- **The deck has zero instants.** `_build_player` builds 20 Creature / 16 Land / 4 Sorcery (Drill Shot). Adding one correctly-built instant converts forced passes into real decisions — no engine edit.
- **Usable timing instants today (registered or via the 4 hardcoded fallbacks):** Lightning Bolt (R, 3 dmg), Burst Lightning (R, 2 dmg), Fireball (X dmg), Shock (2 dmg via `action.py` fallback), Murder/Doom Blade (destroy), Swords to Plowshares (exile), Unsummon (bounce), plus a one-line-registered `TemporaryEffect` "Combat Trick".

**Broken / gated (do not rely on, per verification):**

- **Registered "Giant Growth" is a PERMANENT buff, not until-end-of-turn** (`game_action_util.py:490-498` does `target.power += 3`; survives cleanup). Use a `TemporaryEffect`-based "Combat Trick" instead.
- **Counterspells (Cancel/Negate) are uncastable by an agent.** `valid_targets` (`game.py:249-277`) only understands PLAYER and CREATURE; `target_types=("SPELL",)` returns `[]` and `cast_spell` raises. Counter-wars need STACK targeting — Phase-2, blocked, NOT a flag flip.
- **Searing Spear / Sure Strike / Kindled Fury are unregistered no-ops** — do not put them in the deck.
- **`ManaCost.parse` mis-parses space-delimited costs** (`U U`→CMC 3). Keep all instant costs space-free (`1B`, not `1 B`).
- **`_stack_abilities_enabled=False` does NOT gate spell-vs-spell responses** — it gates only triggered/activated abilities. The timing study needs nothing from this flag for axes 1–2.

## Plan

Ordered; the true prerequisite (the env gate verification proved necessary) is first.

1. **[L] ✅ DONE — decision-point auto-pass gate in the env (THE prerequisite).** *Implemented 2026-06-02.* `SequentialForge2PEnv.__init__` takes `decision_point_mode` (default off); `_update_mask` was split into `_compute_mask()` + a bounded (64) auto-pass loop that skips NEUTRAL windows whose only legal action is PASS. Verified: AggroBot mirror games shrink **~80% (309→57 steps)** with **identical winners**; regression test `test_decision_point_mode_collapses_forced_passes_without_changing_outcome` added (suite 1044 green). *Without it, instants worsen the forced-pass firehose (~709→~1064 raw steps) and bury the signal.* In `sequential_env.py`, refactor the front of `_update_mask` into a reusable `_rebuild_mask()` helper. After the per-state masking dispatch and before the empty-mask backstop, add a bounded loop (e.g. 64 iterations): while `winner is None`, `_interaction_state == NEUTRAL`, and the mask's only legal action is `OFFSET_PASS` (53), call `self.game.pass_priority()` and `_rebuild_mask()`. Stop the moment a real decision exists (>1 legal action, a non-Pass option, a non-NEUTRAL state, or game end). Safe because `pass_priority()` is idempotent and the rebuilt mask re-resolves stack/triggers/damage each pass. **Gate behind a flag** (`is_decision_point`, default off) so the legacy mono-red mirror is not silently collapsed.

2. **[S] ✅ DONE — `TemporaryEffect`-based "Combat Trick" effect.** *Implemented 2026-06-02.* Registered in `game_action_util._register_default_content` (key lowercased to `combat trick`): appends `TemporaryEffect(power_mod=3, toughness_mod=3)` to a creature target. Verified: cast → 5/5, expires to 2/2 at cleanup. (Not the registered Giant Growth — that's the permanent-buff bug.)

3. **[M] Author the non-mirror timing matchup and wire it into self-play.** *Dependency: step 2.* All in `rl/rl_self_play.py`. Split `_build_player` into `_build_tempo_player` (learning seat) and `_build_aggro_player` (fixed opponent). `mirror_draws=False`. Seed the Tempo opening hand with ≥1 instant + lands. Keep costs **space-free**.
   - **Tempo seat (learning):** ~17 Mountain; vanilla creatures (2/2, 2/3, 3/2); 3 Lightning Bolt (R), 2 Burst Lightning (R), 3 Murder (cost `2`), 3 "Combat Trick" (R). Creates three decisions: hold Murder for the bomb (burn can't kill 5/5), snap the trick at the pre-CONFIRM blocks-pending window, hold-up vs tap-out mana.
   - **Aggro seat (fixed):** ~17 Mountain; small attackers (bait); 4 **vanilla 5/5 "Bomb"** — un-burnable, so Murder must be saved for it. Driven by `AggroBot`.

4. **[M] ✅ DONE (2026-06-02) — Behavioral timing metrics, logged over `run_episode` via `MetricsLogger`; report on ≥400 seat-alternated games with Wilson 95% CIs.** Implemented as `rl/metrics_logger.py::TimingMetrics` + `MetricsLogger.log_timing` → `<run>/timing.csv` (raw per-episode counts, derive rates offline). Recorded only for `scenario=="timing"`, agent seat only; the targeted cast is reconstructed across the NEUTRAL→SELECT_TARGET step pair. Card classification is name-based (keep in sync with `_TEMPO_SPECS`). 13 tests in `tests/test_timing_metrics.py`; suite 1057 green.
   - **M1 — CTAB (combat-trick-after-blocks):** fraction of "Combat Trick" casts at the **pre-CONFIRM blocks-pending** window (`phase==DECLARE_BLOCKERS`, `_pending_blocks` non-empty, blocks **not yet confirmed**). *Do NOT key on `_blocks_declared==True` — verified that's too late and wastes the trick.*
   - **M2 — RSBT (removal-saved-for-biggest-threat):** fraction of removal casts whose target was the highest-`effective_power` enemy creature in play. Complement: premature-removal rate.
   - **M3 — RHIW (removal-held-into-window):** fraction of turns the agent had castable removal + mana, passed its own main, and retained it; report hold→hit rate.
   - **M5 — off-turn action utilization:** fraction of off-turn NEUTRAL windows with a legal non-Pass action where the agent acted vs passed (exposure guard).
   - **M6 — self-cast hygiene (regression guard):** fraction of damage instants pointed at own face/creatures (should stay 0%).

5. **[L] MAIN_ONLY vs RESPONSE_WINDOWS ablation on the decision-point wrapper.** *Dependency: 1,3,4.* Hold deck/opponent/reward/arch fixed; vary only *when instants may be cast*.
   - **Arm A — MAIN_ONLY (control):** env flag that in `_mask_neutral` suppresses hand-cast slots for instant-type cards when `priority_player != active_player`. Mask restriction only.
   - **Arm B — RESPONSE_WINDOWS (treatment):** off-turn casting as the engine permits (default).
   Both on the identical decision-point wrapper (horizon matched). ≥5 seeds/arm; paired eval vs fixed `AggroBot`.

6. **[S] Success criteria.** Primary (H1): RESPONSE_WINDOWS beats MAIN_ONLY with non-overlapping Wilson 95% CIs (target ≥ +8–10 pp), paired per-seed. Mechanism (headline figure): CTAB and RSBT learning curves climb *with/before* the win-rate gap opens — the win is *caused by* learned timing. Negative-result guardrail: flat CTAB/RSBT ⇒ credit-assignment/exploration failure; rising metrics with flat win-rate ⇒ deck too shallow (still informative).

7. **[L, Phase 2 / optional] Counter-timing axis (M4).** *Dependency: STACK targeting — blocked.* Extend `valid_targets` + env target mask to STACK objects, then `enable_stack_abilities()`. Defer until axes 1–2 produce results.

## Risks / unknowns

- **The combat-trick window is one step wide.** Must be cast pre-CONFIRM while blocks are pending; after CONFIRM the env immediately `pass_priority()`s and the next defender window is COMBAT_DAMAGE (too late — verified). M1 and the policy's reachable action surface must both target the pre-confirm state. *Test:* re-run the verification trick-window trace through the gated env and assert the trick still resolves before COMBAT_DAMAGE. *Fallback:* if the gate collapses this window, drop axis 2 and run on the burn-timing axis alone.
- **Counterspells uncastable (verified broken).** M4/Deck C depend on STACK-target machinery that doesn't exist. Paper stands on axes 1–2.
- **Off-turn windows are sparse and behavior-dependent** (NAP lands often tapped). Timing may not be *discovered* under exploration. *Mitigation:* seed the Tempo opening hand with an instant + lands; if CTAB/RSBT stay flat, the M-metrics localize it as exploration/credit-assignment failure.
- **`ManaCost.parse` space bug + unregistered no-op instants** are silent failure modes. Keep costs space-free; restrict the deck to the verified-working effect list.
- **Decision-point gate correctness** touches the hot path. Bounded (64) + flag-gated (default off); add an env test asserting (a) a forced-pass-only NAP window collapses and (b) a NAP-with-castable-instant window stays open with ≥2 legal actions.

## Paper payoff

An agent in a **full-rules, two-sided-priority** MTG engine that **demonstrably learns to time instant-speed interaction** — holding removal for the biggest threat (RSBT/RHIW) and snapping combat tricks at the moment blocks are committed (CTAB) — where an otherwise-identical main-phase-only ablation provably cannot. The headline figure (CTAB/RSBT learning curves climbing with/ahead of the win-rate gap, plus the win-equity-of-holding table) shows the win is *caused by* learned timing. By turning priority "noise" (the ~770 forced passes) into a measured, learnable, credit-assignable timing skill via the decision-point SMDP collapse, this is the empirical centerpiece that elevates the engine from infrastructure to a research instrument.

---

## Skill-transfer study (2026-06-02)

Question: does the simple `trick_gate` training produce *transferable* timing intuition, or only the narrow puzzle? Three checkpoints, deterministic eval vs AggroBot (100 games), gate-validated scenarios so WR is a sufficient proxy:

- **tg** — trained on `trick_gate` (1-attacker forced pump).
- **mt_scratch** — from-scratch `mirror_timing` (1000 ep).
- **mt_curriculum** — warm-start from `tg`, fine-tuned on `mirror_timing` (1000 ep).

| checkpoint | trick_gate WR | trick_gate_multi WR | mirror_timing WR | mirror M6 self-burn |
|---|---|---|---|---|
| mt_scratch | 27% | **0%** | 97% | 14% |
| tg | 100% | **0%** | 69% | **90%** |
| mt_curriculum | 100% | **100%** | 99% | 14% |

(`trick_gate_multi` WR robust across 3 seeds: mt_curriculum 100/100/100, tg 0/0/0, mt_scratch 0/0/0. A from-scratch `trick_gate_multi` agent reaches 100%, so the puzzle is directly learnable — the 0%s are transfer failures, not unlearnability.)

**Findings:**
1. **Zero-shot transfer fails — and is negative.** `tg` on `mirror_timing`: WR drops 97→69 and **M6 self-burn jumps 14%→90%**. `trick_gate`'s only targeted spell is Combat Trick (targets your *own* creature), so the agent learned "instants → my own stuff" and now aims Lightning Bolt at its own creatures. The narrow skill does not generalize; it actively mis-generalizes to damage spells. `tg` on the harder `trick_gate_multi`: 0% (can't pick the right block target).
2. **Curriculum works and generalizes.** `mt_curriculum` (tg → mirror_timing) (a) **retains** the trick_gate skill (100%), (b) **matches** from-scratch on mirror_timing (WR 99 vs 97, M6 14 both — the negative self-targeting transfer is washed out by fine-tuning), and (c) **solves the unseen `trick_gate_multi` zero-shot (100%)** where both `tg` and `mt_scratch` score 0%. Combining trick_gate's reactive-pump prior with mirror_timing's multi-creature board skills yields an agent that generalizes to a board *neither* training scenario contained.
3. **Reactive-trick stays ~8% on mirror_timing for all** — timing isn't needed to win there, so no checkpoint uses it more (consistent with: a skill must matter to the reward to be expressed).

**Takeaway:** simple-puzzle training alone produces a narrow, non-transferable (even negatively-transferring) skill; but as a **curriculum stage** it composes with broader training into a more general timing-capable agent. Next: make timing matter in the broad scenario (reward shaping) so the reactive skill is actually expressed at ~8%→higher.

---

## Phase 1 + 2: pending-spell encoding & card understanding (2026-06-02)

**Phase 1** (the core fix): target selection was spell-blind — at SELECT_TARGET nothing in the observation said which spell was being resolved, so the policy learned a spell-independent targeting habit (Combat Trick's "target my own creature") and mis-fired it on Lightning Bolt (self-burn). Now the env injects `obs["pending_action"] = {interaction_state, card_id}` and the encoder appends an 18-d block to the global context: interaction one-hot (8) + the pending spell's effect signature (7) + targets_player/creature (2) + cmc (1). The per-slot scorer can now condition target value on what the spell does, using the per-slot `is_mine` flag.

**Phase 2**: `scenario="trick_gate_mixed"` (Bolt the enemy 3/3 AND pump-block the own-side vs the 4/4, same turn) + a new **target-appropriateness** metric (harmful→enemy, beneficial→own; classified by effect, not name).

**Results (deterministic eval vs AggroBot, Phase-1 arch throughout):**

| checkpoint → eval on mirror_timing | WR | target-appropriateness | M6 self-burn (Bolt) |
|---|---|---|---|
| mt_scratch_p1 (mirror_timing, from scratch) | 96% | **85%** | 22% |
| tg_p1 (trick_gate, buff-only) ZERO-SHOT | 94% | 84% | **21%** |

- **Phase 1 fixes the negative transfer.** A buff-only-trained agent (only ever saw Combat Trick) dropped onto Lightning Bolt zero-shot: **M6 self-burn 90% (pre-Phase-1) → ~20% (Phase-1)**, robust across seeds (23/19/19%). The pending-spell context decouples "which spell" from "which target," so the own-creature habit no longer rides onto the damage spell.
- **The agent differentiates spells by effect.** mt_scratch_p1 hits 85% target-appropriateness = Bolt→enemy ~78% AND Trick→own ~92% *simultaneously* — which a spell-blind (pre-Phase-1) policy is architecturally incapable of (one shared, context-free target ranking can satisfy only one of the two conflicting intents; the pre-Phase-1 mirror agent used a "target enemy" policy → Trick mis-targeted → ~50% appropriateness).

**Limitation (honest):** the `trick_gate_mixed` forced puzzle is **not learnable** from scratch OR via curriculum (from `tg_p1` or `mt_scratch_p1`) under the sparse ±1 reward — WR stays 0%. The winning line is a ~6-step reactive sequence with two correct targeted casts; sampling almost never completes it, so there's no positive gradient to bootstrap (and a buff-only prior makes Bolt self-burn 100% with no wins to correct it). So the "train-on-mixed, eval targeting" validation is blocked; it was run instead on the learnable `mirror_timing` (which has the same Bolt-vs-Trick targeting conflict). Making the mixed puzzle learnable needs reward shaping (Phase 5: dense rewards for killing each attacker / surviving), the same credit-assignment limitation seen elsewhere.

**Takeaway:** Phase 1 (pending-spell encoding) is the load-bearing change for card understanding — it eliminates the 90%→20% self-burn negative transfer and lets one policy target damage→enemy and buff→own at once. Phase 2's mixed *metric* (target-appropriateness) works; the mixed *forced scenario* awaits reward shaping to become a training target.
