# Handover — Combat-trick mastery via stack-awareness

**Branch:** `instant-timing-study` · **HEAD at handover:** `cd20fe36e95`
**Repo:** `/Users/michaelsutanto/forge/forge-game` (Python under `python/`, venv at `.venv`)
**Run tests:** `cd forge-game && PYTHONPATH=python/src .venv/bin/python -m pytest python/tests/ -q`
**Run anything:** prefix `PYTHONPATH=python/src .venv/bin/python ...` (for the web GUI use `PYTHONPATH=python:python/src`).

---

## The goal
Train a **coherent** mono-red mirror player (`mirror_timing`) whose real outplays are the
instant-timing decisions: **hold Lightning Bolt for the right threat**, **hold the Combat Trick
for combat / to save a creature**. Success = it plays well on **greedy/argmax** (no sampling
crutch) and actually *uses the Combat Trick correctly*.

## Where we are
A coherent model already exists and plays a real full game on greedy:
- **`transfer_study/coherent_ep11012.pt`** (latest; ~4500/6000 eps of the coherent retrain).
- Plays `mirror_timing` under **faithful combat** (real post-block priority windows).
- **Lightning Bolt: used well** (hits the biggest threat 100%, ~never self-faces).
- **Combat Trick: used badly** — measured CTAB (cast in the actual combat window) = **7/152 = 0.05**;
  it wastes the pump at sorcery speed 95% of the time.

### Root cause (diagnosed) + the fix already built
The trick is a *conditional, timing* card with two distinct correct uses:
1. **Combat-block pump** (declare-blockers window) — the `trick_gate` scenario teaches this.
2. **Respond-to-removal** (Bolt on the stack at your creature → pump in response to survive) —
   this was **unlearnable** because the observation encoded the stack as only a scalar count;
   the agent literally could not see the incoming Bolt or its target.

**Done this session (committed):**
- **Stack-awareness representation** (`0412cb5`): `obs['stack_top']` now carries the on-stack
  spell's public view + controller + target; the encoder has a `STACK_TOP` block
  (effect signature + is_opponents + targets_my_creature + targets_me; `raw_global_dim` 132→142).
  Verified BPTT re-encode parity = 0.0. **NOTE: this changes the encoder input dim, so old
  checkpoints are NOT directly weight-compatible (see "Warm-start" below).**
- **`save_removal` forced scenario** (`cd20fe3`): opponent pre-casts a Bolt at the agent's only
  creature (on the stack), agent holds priority + a Combat Trick. Respond=win, pass=lose.
  Tests in `python/tests/test_save_removal.py` (3 pass). Isolates the respond-to-removal skill.
- **Faithful combat** (`543135f`): declaring attackers/blocks no longer spends priority → real
  post-attack and post-block priority rounds (combat tricks can blow out after blocks). Combat
  tests updated. New regression `test_defender_gets_post_block_priority_window`.
- **Parallel rollout trainer** `parallel_train.py` (`19eb489`): multi-process rollouts
  (~3 ep/s end-to-end with `--ppo-epochs 2`; rollout-only 4×). Self-play + past-checkpoint
  league; entropy annealing for coherent argmax.
- **GUI fix** (`16afff2`): `play_web` samples the policy (argmax was degenerate mid-training).

## What's LEFT (the remaining work)
1. **Multi-scenario sampling in `parallel_train`** (task): let it sample the scenario per-episode
   from a weighted set so all three trick situations are trained together, e.g.
   `~50% mirror_timing, ~25% trick_gate, ~25% save_removal`. Currently each worker is pinned to a
   single `cfg.scenario` at init — add a `--scenarios "mirror_timing:0.5,trick_gate:0.25,save_removal:0.25"`
   option; the worker picks per episode and builds/holds one env per scenario (or rebuilds).
   `trick_gate` and `save_removal` need `--fixed-opponent aggro` semantics (AggroBot opponent),
   while `mirror_timing` is self-play/league — so the per-episode opponent must depend on the
   sampled scenario (aggro for the puzzles, league/self for the mirror).
2. **Warm-start across the encoder-dim change**: `coherent_ep11012.pt` has `raw_global_dim=132`;
   the new encoder is 142. Add a **tolerant load** that copies every matching-shape tensor and
   re-inits only `global_mlp.0` (the one shape mismatch) — keeps the learned card-encoder + LSTM +
   heads, just relearns the global projection. (Or train fresh; warm-start is faster.)
3. **Train** the mix (warm-start `coherent_ep11012`, faithful combat, name-blind + board-pool +
   bptt, entropy-annealed, ~6000 eps) and **eval**:
   - CTAB (combat-block pump) climbing from 0.05 toward ~0.7+,
   - a new **saved-from-removal** rate (does it respond to Bolts on its creatures?),
   - greedy coherence retained (greedy still develops a board / wins),
   - Bolt usage stays good (rsbt ~1.0, m6 ~0).

## Key commands

Eval combat-trick / bolt timing (the headline metric):
```
PYTHONPATH=python/src .venv/bin/python /tmp/eval_timing.py transfer_study/coherent_ep11012.pt
```
(`/tmp/eval_timing.py` may not exist on a fresh machine — it builds N self-play `mirror_timing`
games with `TimingMetrics` and prints CTAB, trick_offturn, bolt rsbt/m6, target-appropriateness.
Recreate it from `forge2p.rl.metrics_logger.TimingMetrics` + `run_episode` if missing; see the
"eval" pattern in this doc's git history / the conversation.)

Greedy coherence check (does argmax develop a board?): drive a game with
`policy.act(..., deterministic=True)` while the other seat passes; count lands/casts/attacks.

Train (parallel) — **once multi-scenario sampling exists**:
```
PYTHONPATH=python/src .venv/bin/python -m forge2p.rl.training.parallel_train \
  --num-workers 4 --episodes 18000 --resume-from transfer_study/coherent_ep11012.pt \
  --episodes-per-round 16 --min-batch-size 256 --ppo-epochs 2 \
  --scenarios "mirror_timing:0.5,trick_gate:0.25,save_removal:0.25" \
  --name-blind --board-pool --last-opponent-prob 0.3 --random-opponent-prob 0.2 \
  --entropy-coef 0.01 --entropy-coef-final 0.0 --checkpoint-interval 1000
```
(episodes is ABSOLUTE: resume sets start at the checkpoint's episode, so target = start + desired.)

Play the GUI (sampling, full 20-life game):
```
PYTHONPATH=python:python/src .venv/bin/python -m tools.play_web.app \
  --checkpoint transfer_study/coherent_ep11012.pt --scenario mirror_timing --port 8001
# open http://127.0.0.1:8001/ (root, not /state)
```

## GOTCHAS (important — these bit us)
- **MEMORY / OOM:** 6 parallel workers each load ~300 MB of torch; with the GUI also up the box
  OOM-killed training at ~ep10k (no Python traceback, just a "leaked semaphore" shutdown warning).
  **Use ≤4 workers, and don't run the GUI during training.** Checkpoints are frequent so a kill
  only loses a little.
- **`.pt` files are gitignored** — checkpoints live untracked under repo root and `transfer_study/`.
  `parallel_train` writes `parallel_ppo_lstm_encoder_ep%05d.pt` to CWD; snapshot good ones to
  `transfer_study/` before they're overwritten.
- **Encoder-dim change breaks naive checkpoint loads** — see "Warm-start" above. `_load_policy_state`
  uses strict load; you need a tolerant variant for the cross-dim warm-start.
- **Greedy vs sampling:** a mid-training policy's argmax can be degenerate (durdle on 0 lands).
  Coherence comes from entropy annealing + enough training; verify greedy explicitly.
- **`parallel_train` is BPTT-only**; the serial BPTT update is the wall-time bottleneck (per-step
  batch=1 encoder forwards, Python-bound — *more torch threads make it slower*; main is pinned to
  1 thread). `--ppo-epochs` is the speed knob. A future win is batching the encoder in the update.
- **Faithful combat** means advancing a combat step now needs BOTH players to pass; any new
  combat test must reflect that (`test_combat_scenarios._pass_through` helper).

## Open research question (from the user) — worth keeping in mind
Earlier we found the "face-erosion" in the 20-life mirror was likely **the metric, not the agent**:
the full-game read metric labels "should go face" by the *beatdown-index sign*, a crude
unblocked-clock proxy with no oracle. A proper **mid-game forward-sim oracle** (clone state, play
both Bolt targets to terminal, label the winner) would tell agent-error from metric-error. Not
required for combat-trick mastery, but it's the honest way to score the bolt read in full games.

## Status of background processes at handover
- The coherent retrain was **paused** (checkpointed at `coherent_ep11012`); not running.
- A GUI may be running on `:8001` (coherent_ep11012). Safe to kill: `pkill -f play_web`.

## Test status
Full suite was green (~1095) before the stack-awareness + scenario additions; the new/affected
tests pass: `test_save_removal.py` (3), `test_environment.py`, `test_block_mask_backstop.py`,
`test_intuition.py` (BPTT parity), `test_bptt.py`. Re-run the full suite first thing.
