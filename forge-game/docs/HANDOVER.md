# forge2p — Handover / Continue Here

_Last updated: 2026-06-02. Read this top-to-bottom, then `docs/RESEARCH_PLAN.md` and `docs/INSTANT_TIMING_PLAN.md`._

You are picking up an in-progress research effort: training an RL agent to play Magic: The Gathering on a clean-room Python reimplementation of the Forge engine (`forge2p`). This doc gets you fully oriented and tells you the exact next action.

---

## 0. The ONE next action

The **instant-timing study has a first positive result** (2026-06-02). The agent **demonstrably learns to time an instant** in the `trick_gate` forced-timing puzzle (WR 0%→100%, reactive-trick 0→100%), and **card understanding transfers** by effect (Lightning Bolt → unseen-name "Volt Strike": identical behavior). Two encoding bugs that confounded earlier flat results are fixed.

**What got done (committed on branch `instant-timing-study`):**
- Trainer plumbing + behavioral timing metrics (`TimingMetrics` in `rl/metrics_logger.py`: CTAB, `trick_offturn`, RSBT, RHIW, M6, off-turn util → `<run>/timing.csv`). `evaluate_timing()` measures these **deterministically** (training-time CSV logs *stochastic* episodes and understates a learned multi-step skill — use the deterministic eval for any claim).
- **Encoding fix 1** — `is_controlled_by_me` flag in the card descriptor (16→17): the slot scorer is position-agnostic, so without it the agent couldn't tell its own creatures from the opponent's. **M6 self-burn ~50%→15%.**
- **Encoding fix 2** — effect descriptors (`effect_descriptors.py`, desc 17→24: deals_damage/amount, destroys, buff_power/toughness, bounces, exiles). Makes same-effect cards share features so the name embedding isn't load-bearing → transfer.
- **Scenarios** — `mirror_timing` (symmetric mono-red + Bolt + Combat Trick, ~50% baseline), `mirror_timing_transfer` (Bolt→Volt Strike), `trick_gate` (forced-timing puzzle; only winning line = reactive Combat Trick on the opponent's turn).

**Results (deterministic eval vs AggroBot):**
- `trick_gate`: ep100 WR 0% (never casts trick) → ep200+ **WR 100%, reactive-trick 100%**. Learned timing.
- `mirror_timing` (winnable but timing not *required*): wins ~50% self-play / 60–80% vs AggroBot, but reactive-trick stays ~6% → **winnable ≠ learns timing** (the skill must matter to reward).
- Transfer: train on Bolt, eval on Volt Strike → **byte-for-byte identical** WR/M6/RSBT/reactive across 3 seeds.

**The ONE next action — make the puzzle force *declare-blockers-specific* timing.** `trick_gate` is one-attacker, so any off-turn cast wins (CTAB-at-declare-blockers stays 0; `trick_offturn` is what moves). Build a **multi-attacker variant** where the agent must see which creature is blocked before pumping — then CTAB becomes the success metric. Then: reward-shaping to make timing matter in `mirror_timing`, and a richer transfer set (Shock/Murder/Doom Blade). The MAIN_ONLY vs RESPONSE_WINDOWS ablation (§5 step 5) is still the publishable comparison — run it on `trick_gate` (Arm A = `main_only_instants`, already a flag on `SelfPlayEnv`).

Reproduce: `--scenario trick_gate --decision-point-mode --fixed-opponent aggro --episodes 600 --learning-rate 3e-4 --critic-warmup-updates 5 --randomize-env --disable-epsilon`, then `evaluate_timing(policy, 50, seed, "trick_gate")`.

---

## 1. What this is & the research thesis

- **forge2p** = a Python port of Forge's MTG rules engine, in `forge-game/python/src/forge2p/`, with a Gymnasium env (`SequentialForge2PEnv`, 54 discrete action slots) and a PPO+LSTM self-play trainer. ~1044 tests.
- **Goal:** train an agent that plays MTG well, and write a paper. The distinctive contribution is studying **"priority noise"** — the long-horizon credit-assignment problem created by MTG's instant-speed two-sided priority. ~86% of raw env steps are "pass priority."
- **Current research step:** make instant/priority *timing* a learnable decision and show an agent learns it (hold removal for the real threat; cast combat tricks at the right moment) where a main-phase-only ablation cannot.

## 2. Repo & how to run

- Repo root: `/Users/michaelsutanto/forge`. Work in `forge-game/`. Venv: `forge-game/.venv/bin/python` (Python 3.11; has torch, gymnasium, numpy, fastapi, uvicorn).
- **Run engine/RL code from `forge-game/`** with `PYTHONPATH=python/src`. Run **tools** (e.g. the web app) with `PYTHONPATH=python:python/src`.
- Tests (must stay green): `cd forge-game/python && PYTHONPATH=src ../.venv/bin/python -m pytest tests/ -q` → **1044 passed**.
- Nothing is committed this session — all work is in the working tree. `*.pt` checkpoints, `training_runs/`, `eval_results/` are gitignored.

## 3. Engine & RL pipeline state (what works)

- **Engine:** dataclass/event-driven, faithful 12-phase turns, combat, a real LIFO stack, SBAs. **Off-turn instant casting on the stack works** (verified) even with `_stack_abilities_enabled=False` (that flag only gates *triggered/activated* abilities, not spell-vs-spell responses).
- **Env:** `SequentialForge2PEnv` (`sequential_env.py`) — 54 slots (10 hand, 20 own board, 20 opp board, opp/self player, Confirm=52, Pass=53), boolean action mask, 8-state `InteractionState` machine. It **already surfaces cast-vs-pass to the non-active player** during stack responses and declare-blockers.
- **Trainer:** `rl/training/rl_self_play_ppo_lstm_encoder.py` — PPO + LSTM + learnable encoder. Now has **real per-actor GAE** (`--gamma`, `--gae-lambda`), **critic warm-up** (`--critic-warmup-updates`), an optional **KL-to-reference anchor** (`--kl-coef`/`--kl-anchor`), **fixed-opponent training** (`--fixed-opponent aggro`), and **metric logging** (`MetricsLogger` → `training_runs/<run>/episodes.csv` + `events.jsonl`).
- **Eval:** `rl/inference/evaluate_policy.py` — seat-alternated WR vs random + a checkpoint ladder; writes `results.{csv,md,json}`. `evaluate_vs_aggro` (in the trainer) logs WR vs the fixed AggroBot each checkpoint.
- **Baseline/demonstrator:** `rl/aggro_bot.py::AggroBot` (beats random ~93%). The older `rl/scripted_bot.py::ScriptedControlBot` is a control bot that LOSES to random ~100% in this aggro meta — do not use it as a baseline.
- **Imitation:** `rl/imitation/bc_from_scripted.py` behavior-clones AggroBot (steady supervised curve; warm-start for PPO).
- **Play vs the policy:** web app `tools/play_web/app.py` (FastAPI; `cd forge-game && PYTHONPATH=python:python/src .venv/bin/python -m tools.play_web.app --checkpoint policy_v2_fixed.pt --port 8000`, open http://127.0.0.1:8000; stop with `lsof -ti:8000 | xargs kill`). CLI version: `rl/inference/play_vs_policy.py`. A server may currently be running on :8000.

## 4. Results so far (honest)

- Self-play on the legacy mono-red mirror **plateaus ~60% vs AggroBot and cycles non-transitively** (it's a shallow deck + single opponent). GAE + lr↓ + critic warm-up *stabilized* it (no collapse) but didn't raise the ceiling; the **KL anchor backfired** (collapsed at 0.5, pinned at baseline at 1.0).
- Two bugs found by playing it and fixed: (a) the env could dead-end with a zero-legal-action state — fixed by checking the winner *after* `_update_mask` in `step()`; (b) the policy burned its own face ~18% of the time because the player-target slots were encoded from `[life, mana]` only — fixed by adding an **`is_opponent` flag** to `_encode_player` in `features/sequential_encoder.py` (input 2→3). Retrained → **0% self-burn**, ~60% vs AggroBot, 98% vs random.
- **Conclusion:** the *learning signal* is fixed; the low ceiling is a **scope** problem. Hence the instant-timing study (a deeper deck + real priority decisions) — the research-pushing direction.

## 5. THE CURRENT TASK — instant-timing study

Full plan + verified engine facts: **`docs/INSTANT_TIMING_PLAN.md`** (read it). Status:

- **Step 1 ✅ DONE — decision-point gate.** `SequentialForge2PEnv(decision_point_mode=True)` auto-passes NEUTRAL windows whose only legal action is PASS, collapsing the ~770 forced passes. Verified ~80% fewer steps, identical winners; regression-tested. `_update_mask` was split into `_compute_mask()` + a bounded auto-pass loop.
- **Step 2 ✅ DONE — Combat Trick effect.** Registered in `game_action_util._register_default_content` (registry key is **lowercased**: `"combat trick"`): +3/+3 `TemporaryEffect` until end of turn. (The registered "Giant Growth" is a permanent-buff BUG — do not use it.)
- **Step 3 ✅ DONE (env side) — timing decks + scenario.** `SelfPlayEnv(scenario="timing")` builds **Tempo** (`players[0]`, the learning seat: vanilla creatures + 3 Lightning Bolt, 2 Burst Lightning, 3 Murder, 3 Combat Trick) vs **Aggro** (`players[1]`, fixed AggroBot: small attackers + 4 un-burnable vanilla **5/5 "Hill Giant Bomb"**). Built in `rl/rl_self_play.py` (`_build_tempo_player`/`_build_aggro_player`, `_configure_tempo_hand`/`_configure_aggro_hand`). The legacy `scenario="mirror"` is the default and unchanged. Also fixed a latent bug: a targeted spell with no legal target is no longer offered (`_mask_neutral` now checks `valid_targets`), which had dead-ended games when Combat Trick/Murder were cast with no creature in play. **Verified: 0 dead-ends in 20 games, instants castable, ~7–8 off-turn decision windows/game.**
- **Step 3 ✅ DONE — trainer plumbing.** `scenario` / `decision_point_mode` are in `PPOSelfPlayEncoderConfig`, threaded into `train_self_play` + `evaluate_vs_aggro`, and exposed as `--scenario {mirror,timing}` / `--decision-point-mode`. Only the **launch** (§0 step 4) remains.
- **Step 4 ✅ DONE — behavioral timing metrics.** Implemented in `rl/metrics_logger.py::TimingMetrics`, recorded over `run_episode` (agent seat, `scenario=="timing"` only), logged to `<run>/timing.csv` via `MetricsLogger.log_timing` (raw per-episode counts; derive rates offline). 13 tests in `tests/test_timing_metrics.py`. Definitions implemented (the CTAB one is a verified correction):
  - **CTAB:** fraction of Combat Trick casts at the **pre-CONFIRM blocks-pending** window (`phase==DECLARE_BLOCKERS`, `_pending_blocks` non-empty, blocks NOT yet confirmed). Do NOT key on `_blocks_declared==True` — that's too late and wastes the trick (verified).
  - **RSBT:** fraction of removal casts that hit the highest-`effective_power` enemy creature; complement = premature-removal rate (removal spent while a strictly larger enemy creature was present).
  - **RHIW:** fraction of turns with castable removal + mana where the agent passed its own main and held the removal into a later window (+ hold→hit rate).
  - **M6 self-cast hygiene:** fraction of damage instants pointed at own face/creatures (should stay 0% — regression guard for the is_opponent fix).
- **Step 5 ⛔ TODO — the publishable ablation:** MAIN_ONLY vs RESPONSE_WINDOWS. Arm A: a flag that, in `_mask_neutral`, suppresses hand-cast slots for Instant-typed cards when `priority_player != active_player` (instants degrade to sorcery speed). Arm B: default (off-turn casting allowed). Both on the decision-point gate so horizons match; ≥5 seeds each; paired eval vs AggroBot. Success: B beats A with non-overlapping Wilson 95% CIs AND CTAB/RSBT learning curves climb with/ahead of the win-rate gap.
- **Phase 2 (later):** counter-timing is BLOCKED — counterspells are uncastable by the agent (`valid_targets` has no SPELL/STACK target). Needs real engineering. Don't promise it.

## 6. Verified engine facts & gotchas (traps that will bite you)

- **Architecture drift = stale checkpoints.** The encoder changed (added `confirm_emb`/`pass_emb`, then the `is_opponent` flag → `player_mlp` input 2→3). **Only the v2 checkpoints load now:** `bc_aggro_v2.pt`, `policy_v2_fixed.pt` (current best, 0% self-burn), and the `stab_v2` run's `self_play_policy_ppo_lstm_encoder*.pt`. The pre-v2 files (`bc_aggro.pt`, `policy_stabilized_B_ep650.pt`, `ft_vs_aggro_best_ep300_77pct.pt`) are **dead** — don't try to load them. If you change the encoder again, retrain (BC then fine-tune; ~6–8 min).
- **`ManaCost.parse` mis-parses space-delimited costs** (`"U U"`→CMC 3). Keep all costs **space-free** (`"1R"`, `"2"`).
- **Spell-effect registry keys are lowercased** (`_SPELL_EFFECTS["combat trick"]`). Self-play decks are built from explicit `Card(...)` and dispatch through `_SPELL_EFFECTS` + 4 hardcoded fallbacks in `action.py` — NOT cardsfolder. Working timing effects: Lightning Bolt, Burst Lightning, Fireball, Shock, Murder, Doom Blade, Swords to Plowshares, Unsummon, Combat Trick. `Searing Spear`/`Sure Strike`/`Kindled Fury` are unregistered no-ops — don't use.
- **The combat-trick window is one step wide** (pre-CONFIRM, blocks pending). After the defender CONFIRMs blocks the env immediately passes priority and the next window is COMBAT_DAMAGE (too late). This shapes CTAB and the agent's reachable line.
- **Learning-signal caveats:** the LSTM still does NOT backprop through its recurrence (it re-evaluates from stored hidden states — effectively decorative); proper truncated BPTT is a known TODO (RESEARCH_PLAN.md). The observation omits graveyard/library/stack contents and opponent hand identities (perfect-info posture: `serialize()` exposes both hands; encoder re-orients to `priority_player`).
- **Eval noise:** 30–50-game win-rates are ±9–16% per point. Trust means over ≥120 games / Wilson CIs.
- **`run_episode` self-play logs BOTH seats interleaved**; GAE is computed per-actor. With `--fixed-opponent aggro`, only the agent (`players[0]`) is logged and AggroBot plays `players[1]`. WR is scored as `winner == players[0]`.

## 7. Key files

| Path (under `forge-game/python/src/forge2p/`) | What |
|---|---|
| `sequential_env.py` | the 54-slot env; `decision_point_mode`, `_compute_mask`/`_update_mask`, `_mask_neutral` (valid-target guard), interaction states |
| `game.py` | rules core; `_can_cast_card` (instant timing gate ~L817), `valid_targets`, stack, priority |
| `features/sequential_encoder.py` | observation encoder; `_encode_player` has the `is_opponent` flag (input dim 3) |
| `game_action_util.py` | spell-effect registry; `_register_default_content` (Combat Trick registered here) |
| `rl/rl_self_play.py` | `SelfPlayEnv` (`scenario`, `decision_point_mode`), the mirror + timing decks, opening hands |
| `rl/training/rl_self_play_ppo_lstm_encoder.py` | canonical trainer (GAE, critic warm-up, KL, fixed-opp, metrics, `evaluate_vs_aggro`) — **needs scenario/decision_point_mode plumbing** |
| `rl/aggro_bot.py` | `AggroBot` — demonstrator + fixed baseline |
| `rl/imitation/bc_from_scripted.py` | behavior cloning warm-start |
| `rl/inference/evaluate_policy.py` | eval harness (vs random + ladder) |
| `rl/inference/play_vs_policy.py` / `tools/play_web/app.py` | play against a checkpoint (CLI / web) |
| `rl/metrics_logger.py` | CSV/JSONL run logging |
| `rl/legacy/` | dead string-action-era code (quarantined; do not import) |

## 8. Docs & memory

- `docs/PROGRESS.md` — full project state + everything done this session (read for context).
- `docs/RESEARCH_PLAN.md` — the priority-noise research plan, methodology, paper framing, prior-art positioning.
- `docs/INSTANT_TIMING_PLAN.md` — the current task's detailed, engine-verified plan (steps 1–7, metrics, ablation, success criteria).
- `docs/RL_STRATEGY.md` — the original priority-noise memo.
- Persistent memory for this project lives at `/Users/michaelsutanto/.claude/projects/-Users-michaelsutanto-forge/memory/forge2p-project.md` (a running log of decisions/findings; update it as you go).

**Working style that's paid off:** play the agent in the web app and watch for dumb behavior — that loop found both the self-burn and the dead-end bugs. After any change, run the test suite and a behavioral probe (count the specific behavior before/after, like the self-burn 18%→0% check). Be honest in the docs about what's measured vs assumed.
