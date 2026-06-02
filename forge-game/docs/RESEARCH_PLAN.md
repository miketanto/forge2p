# forge2p Research Plan: Solving Long-Horizon Credit Assignment in a Full-Rules MTG RL Environment
_Last updated: 2026-06-01_

**Thesis.** The single most important fact in our codebase invalidates the framing that has driven the project so far: the trained scenario — a mono-red mirror — contains **zero instant-speed cards** (Drill Shot is a `Sorcery`, `rl_self_play.py:136`; off-turn casting is gated to `Instant`/`FLASH`, `game.py:817`). So the "priority noise" we set out to solve is not instant-speed cast-vs-pass branching at ~770 windows; it is ~770 **forced single-option Pass windows**, padding a ~900-step episode whose only reward is a terminal ±1 broadcast onto every step. The real bottleneck is therefore not the action space and not hidden information — it is that **our learning signal is broken** (`advantages = returns - values`, no discount, no GAE, no BPTT — `rl_self_play_ppo_lstm_encoder.py:370`; this is REINFORCE-with-baseline mislabeled as PPO) **and our self-play has no fixed anchor**, so it cycles non-transitively. The single most promising path is the cheapest one: collapse the forced-pass horizon, fix the advantage/critic math (real GAE + γ<1 + potential-based shaping), and add a fixed external baseline plus an opponent pool — *before* touching architecture, imitation, or search. None of these require new research; they are the literature-blessed remedies (Schulman et al. 2016; Ng, Harada & Russell 1999; Vinyals et al. 2019) for exactly the regime we are in, and there is **no positive learning result yet** to defend the current design.

> **Implementation note (2026-06-01).** Phase 0c below assumed `ScriptedControlBot` could be the fixed baseline. It cannot: measured, it **loses to a random policy ~100%** (it is a *control* bot that holds removal for power≥4 threats that never exist in this 3-power deck and only attacks "when safe"). It was replaced by **`forge2p/rl/aggro_bot.py::AggroBot`** (curve out, attack with everything, Drill Shot the face), which **beats random ~93%** and is now both the fixed eval baseline and the behavior-cloning demonstrator. A first imitation result already exists: **`forge2p/rl/imitation/bc_from_scripted.py`** behavior-clones AggroBot and reaches **~89% val action-accuracy and 90–100% win-rate vs random with a smooth, monotone curve** — the project's first positive, *steady* learning result. This is the recommended simple start; it produces a warm-start checkpoint that PPO can fine-tune (`--resume-from`). Use AggroBot (not ScriptedControlBot) wherever Phase 0c/methodology says "fixed baseline."
>
> **Phase 0a + 1a are done (2026-06-01).** *Phase 0a (env bug):* the real root cause was **not** a masking gap — `step()` checked the winner *before* `_update_mask()`, which auto-resolves combat damage and can end the game; a lethal-damage finish returned `terminated=False` with an empty mask and the next `step()` crashed. Fixed by checking the winner after `_update_mask` (+ an empty-mask backstop). *Phase 1a (GAE):* `calculate_advantages` now does proper per-actor GAE (`gamma=0.99`, `gae_lambda=0.95`) instead of broadcast-±1; added `--fixed-opponent aggro` and `--aggro-eval-games`. *First result:* fine-tuning the BC warm-start vs the fixed AggroBot raised WR-vs-AggroBot from the **46–50%** BC baseline to a confirmed **77% peak at ep300** (100-game eval), but it **collapsed to 49% by ep500** — the signal fix works yet training is **unstable**. This is exactly the regime Phase 1c/3d address (untrained critic → critic warm-up/value pretrain; no drift control → KL-to-BC anchor; single opponent → opponent pool; possibly lower lr).
>
> **Stabilization sweep done (2026-06-02).** A 4-config sweep (control / lr↓+critic-warmup / +KL0.5 / +KL1.0) found that **lower lr (1e-4) + critic warm-up** is the stabilizer: it removed the catastrophic collapse (late-stage floor 47% vs control's 30%, late mean 57%, ends ~63%, above the 50% BC baseline). **The KL-to-BC anchor was counterproductive** — at 0.5 the policy collapsed to ~20%, at 1.0 it was pinned at baseline. Lesson for this codebase: anchor to a *strong* reference or not at all; the simple optimization fixes (lr, critic warm-up) mattered more than drift control here. The remaining gap to a *high-and-flat* curve points at the unaddressed items: a richer/instant deck and an **opponent pool** (the single fixed AggroBot caps the ceiling and invites exploit-then-plateau).

---

## What the Evidence Says

The new `evaluate_policy.py` harness produced four results. Read together with the codebase facts, they pin down the diagnosis precisely.

**1. Random sanity is 46.7%, and every checkpoint beats random ~85% instantly (by ep10).**
A random policy in a seat-alternated mirror should win ≈50%; 46.7% is within noise of a working, roughly-fair harness (and the small deficit is consistent with the zero-legal-action env bug occasionally costing the random agent a game — see below). The fact that ep10 already wins ~85% vs random tells us the policy learns *the trivial aggro line* almost immediately: in a mono-red mirror with no instants, "play creatures, attack, point Drill Shot at face/blockers" is a shallow strategy that a few gradient steps find. **Beating random is a dead bar.** It measures nothing past ep10 and must be retired as a progress metric.

**2. The ladder is non-transitive: ep4900 loses to ep10 (30%) but beats ep4100 (68%).**
This is the textbook signature of naive single-line self-play chasing a rock-paper-scissors cycle with catastrophic forgetting — named explicitly in the self-play literature (Heinrich & Silver 2016; Lanctot et al. 2017) and in AlphaStar (Vinyals et al., *Nature* 2019), whose League exists precisely to defeat it. "ep N beats ep N−1" is *expected even with zero true skill gain* when there is no fixed opponent and no population. **Root cause: opponent-distribution non-stationarity, not policy capacity.** Our config has `last_checkpoint_opponent_prob` and `random_checkpoint_opponent_prob` both defaulting to `0.0` — historically pure mirror self-play with no anchor.

**3. ~86% of steps are Pass; in this deck almost all are *forced*.**
Fact 1 above is load-bearing and corrects the project's founding premise. Because the non-active player can never cast anything in this deck, every off-turn priority window has exactly one legal action. The episode is ~900 steps of which ~770 are forced no-ops. This means the cheapest possible fix — auto-resolving Pass-only windows — *does* help enormously **in the only scenario we actually train**, directly contradicting the earlier survey framing (which argued auto-pass "does not help" because instants create cast-vs-pass everywhere). That argument is true for *general MTG* and false for *our env today*. Build for today; gate the instant-aware machinery behind a flag for future decks.

**4. No GAE, no discount, mono-mirror, perfect info.**
- `calculate_advantages` (line 370) sets `advantages = returns - values` with the terminal ±1 broadcast to every transition; `gamma` is genuinely absent from the config (verified, no matches). This is the **maximal-variance corner of the GAE family** (γ=1, λ=1) over a ~900-step horizon, *with a critic deliberately mis-trained to regress ±1 onto turn-1 states*. The baseline cannot reduce variance because its target carries no per-state information, so A_t ≈ ±1 at almost every step — the 770 trivial passes on a winning trajectory each receive the *full* +1 credit, identical to the genuinely good decisions. Signal-to-noise of the policy gradient is ~14%.
- `ppo_update` (line 426) re-runs each transition from its *stored* `(state_h, state_c)` with `random.shuffle` (line 410) destroying temporal order. There is **no BPTT**. The `LSTMCell(global_dim=64, 128)` recurs over the 64-dim global vector only — and never backprops through that recurrence. The LSTM is decorative.
- Perfect information: `game.serialize()` exposes both hands and libraries. In a mirror, both seats can "cheat" symmetrically; the learned equilibrium can rely on reading the opponent's hand, a strategy with zero analog in real play (the "cheating agent" failure; Frank & Basin 1998). This plausibly *contributes to* the non-transitive wandering — perfect-info self-play has no incentive to learn belief-management structure that would stabilize the equilibrium.

**Diagnosis, ranked.** (a) Broken learning signal (uniform ±1 credit, no discount, mis-trained critic, inert recurrence) → each PPO update is a high-variance nudge with no value anchor. (b) Unanchored, non-stationary self-play → updates traverse a strategy cycle instead of climbing. (c) Forced-pass horizon inflation → the credit chain is ~9× longer than it needs to be. (d) Perfect-info posture → a soundness ceiling and a likely cycling contributor. **(a)+(b)+(c) are cheap to fix and are the whole story for the current negative results; (d) is a ceiling, not the present blocker.** A correctness aside: `evaluate_policy.py` counts a `stuck` state ("env reached a state with no legal action — env bug"); this silently corrupts episodes and rewards and must be fixed before any A/B test is trustworthy.

---

## Solution Space

For each family: cited methods, mapping to our files, expected impact, effort/risk.

### A. Decision-point / timing abstraction (SMDP collapse)
**Methods.** Options / semi-MDP framework (Sutton, Precup & Singh 1999): an option ⟨I, π, β⟩ induces an SMDP whose Bellman backup discounts by γ^k over option duration k. Event-driven decision epochs (the load-bearing SMDP cites are Bradtke & Duff 1994; Mahadevan et al. 1999 — note the earlier survey's attribution of the event-driven framing to Menda et al. 2017 is **overstated**; that paper is about macro-actions in asynchronous Dec-POMDPs, not engine-queries-agent-at-epochs). Learned commitment via FiGAR (Sharma, Lakshminarayanan & Ravindran 2017 — corrected authorship) and TempoRL (Biedenkapp et al. 2021), with AlphaStar's "delay" head (Vinyals et al. 2019) as the production form. Macro-actions (McGovern & Sutton 1998) for forced sub-interactions.
**Maps to.** A `DecisionPointEnv` wrapper around `SequentialForge2PEnv` that loops `step` with `OFFSET_PASS` until `is_decision_point(game, mask)` fires or the game ends. For *this* deck the predicate is trivial: open a window only when there is a non-Pass legal action or a pending `InteractionState`. Pure SMDP collapse; reward-preserving (γ^k=1 under γ=1). Insertion point: after `_update_mask()` in `sequential_env.py:step` (~line 158) and `_update_mask` (~line 605).
**Impact.** Trajectory 900 → ~20–30; ~2 orders of magnitude variance reduction on the MC return. High.
**Effort/risk.** S–M / Medium. The only risk is collapsing a window where instant-speed action mattered — *impossible in the current deck*; gate behind a flag for future instant decks. Defer factored "what/when" heads (no instant decisions to factor yet).

### B. Credit-assignment fixes (the learning signal)
**Methods.** GAE / TD(λ) (Schulman et al. 2016): δ_t = r_t + γV(s_{t+1}) − V(s_t), Â_t = δ_t + γλ Â_{t+1}; defaults γ∈{0.99,0.997}, λ≈0.95. γ<1 as a regularizer (Amit, Meir & Ciosek 2020 — lower γ ≡ explicit regularizer; γ=1 over T≈900 "only cumulates variance and noise"). Potential-based shaping F=γΦ(s′)−Φ(s), the *unique* policy-invariant form (Ng, Harada & Russell 1999; dynamic extension Devlin & Kudenko 2012). Proper truncated BPTT + burn-in to fix hidden-state staleness (R2D2, Kapturowski et al. 2019). Average-reward (Wan, Naik & Sutton 2021) is **wrong-fit** — MTG is episodic with a clean terminal.
**Maps to.** `calculate_advantages` (line 362–374): rewrite to the backward GAE recursion with the critic target as the λ-return (`advantages + values`), *not* the broadcast ±1. Add `gamma`, `gae_lambda` to `PPOSelfPlayEncoderConfig`. Add `reward`/`next_value`/`done` to `Transition` (line ~247; the per-step reward at line ~339 is currently discarded). Move `random.shuffle` to operate on minibatch *sequences*, not pre-advantage steps. Φ from `game.serialize()` (life diff + small board-power term). BPTT: restructure the rollout buffer into per-episode length-L sequences (L≈16–32) with B≈4–8 burn-in.
**Impact.** Highest single-edit leverage. GAE alone stops uniform-±1 credit and stops the critic calling turn-1 a win. PBRS densifies the ~20 decision points (and *only works with* bootstrapping — adding γΦ′−Φ to a γ=1 MC return telescopes to a constant and does nothing, so B must follow real GAE). BPTT makes the recurrence functional. High.
**Effort/risk.** GAE+γ+PBRS: Low–Med / Med (changes the core signal — validate against a fixed baseline). BPTT: Med–High / correctness fix, mechanical (MarcoMeter's recurrent-PPO repo is a near-drop-in reference).

### C. Opponent diversity + a FIXED baseline (anti-cycling)
**Methods.** Fictitious self-play (Heinrich & Silver 2016 — best-respond to the uniform mixture of past selves, approaches Nash, breaks cycles); PSRO populations (Lanctot et al. 2017); League / PFSP (AlphaStar, Vinyals et al. 2019); OSFP toward recent checkpoints (ByteRL: Xiao, Zhang et al. 2023).
**Maps to.** Wire `ScriptedControlBot` (`rl/scripted_bot.py`) in as a permanent opponent and metric anchor — it already implements the trainer's `act(...)` 6-tuple, but needs two fixes: it reads `env._interaction_state`/`_pending_source` via an `env` passed to `__init__` (the trainer builds opponents with no env handle), and it keys on `"Shock"`/`"Battlegrowth"` which **do not exist** in the deck (only `Drill Shot` matches — its "smart" branches are dead). Turn on `last_checkpoint_opponent_prob≈0.3`, `random_checkpoint_opponent_prob≈0.2` (plumbing exists, gated off by default-0). Persist scripted-bot win-rate every checkpoint via the already-imported `MetricsLogger`.
**Impact.** This is the *cure* for the non-transitivity result and the *yardstick* for everything else. Without it, you cannot tell skill gain from cycling. High.
**Effort/risk.** S each / Low.

### D. Imitation / offline warm-start from 17lands
**Methods.** AlphaStar's recipe (Vinyals et al. 2019): SL pre-train on human replays, then a **persistent KL-to-supervised-policy penalty throughout RL** to bias exploration and stop drift — the anti-collapse mechanism we lack entirely. Suphx (Li et al. 2020): SL→self-play + global-reward predictor for a hidden-info game. Offline RL: IQL (Kostrikov, Nair & Levine 2022, best fit — never queries OOD actions, degrades gracefully to BC as β→0), AWAC (Nair et al. 2020, cleanest IL→online bridge), CQL (Kumar et al. 2020, second choice), BCQ (Fujimoto et al. 2019, historical). Decision Transformer is **wrong-fit** (needs action sequences we don't have; fails stitching; collapses under stochasticity — Yamagata et al. 2022). BC's O(εT²) compounding (Ross et al. 2011) is mitigated by the §A horizon collapse; DAgger is wrong-fit (no interactive oracle).
**Maps to.** The data pipeline is further along than the action *granularity* it can supply. `state_reconstructor.py` emits `TurnSample(state, name-level actions, game_won)` with **no priority/instant granularity**. The IL trainer exists at **`rl/legacy/rl_self_play_ppo_lstm_il.py`** (corrected path — not `training/`). **What is learnable:** a turn-level value head `V(s)≈P(win)` from `game_won` (immune to the action mismatch; doubles as Φ for shaping) and coarse action *priors* (land/cast/attack/block). **What is NOT learnable:** the 54-slot sequence and instant timing — the corpus is silent on the very micro-decision the project was named for. **Blocking risk:** `replay_data_public.FDN.PremierDraft.csv` is a 756-byte **macOS Alias stub** (verified; it sits at `forge-game/`, aliasing the real 5.2 GB file), so every reconstructed state currently rests on an unverified, starved Arena-ID mapping.
**Impact.** Fixes exploration/cycling (human prior + KL anchor) and densifies reward (value head). Does **not** teach instant timing; bounded by perfect-info inflation and average-human skill. Med.
**Effort/risk.** L / High — premature until B+C demonstrably move the scripted-bot win-rate, and blocked on data ingestion.

### E. Richer observation / hidden-info handling
**Methods.** Information-set observation encoding (mask opponent hand/library, replace with a learned "unknown"/belief summary); auxiliary tasks (UNREAL, Jaderberg et al. 2017 — dense self-supervised gradients into the starved 64-dim bottleneck: predict winner-from-state, next-turn life, combat survival).
**Maps to.** `sequential_encoder.py` encodes only HAND, own/opp BATTLEFIELD, a scalar stack size — no stack contents, graveyard, or library (the heavier `observation_encoder.py` does encode these but is unused). For the sorcery-only deck this is **low priority** (graveyard inert, stack trivial). Aux heads off the LSTM hidden in `RecurrentPPOEncoderPolicy.forward` are cheap and compose with everything.
**Impact.** Aux heads: Med (better critic/representation). Richer zones: low until the deck grows instants/recursion. Info-set encoding: the principled fix for the perfect-info ceiling, low compute, but a *ceiling* fix not a present blocker.
**Effort/risk.** Aux: Low–Med / Low. Zone changes: Med / Med (invalidates checkpoints — see hygiene below).

### F. Search / IS-MCTS (later)
**Methods.** Ensemble-determinized IS-MCTS (Cowling, Powley & Whitehouse 2012; the MTG benchmark Cowling, Ward & Powley 2012 used **simplified lands+vanilla-creatures, no stack/priority/instants** — its sub-second/move numbers are a lower bound, not a promise). Repairs strategy fusion; ~20–40 determinizations × few-hundred sims; rollout policy dominates (a randomized weak bot beats uniform-random and deterministic-expert). ReBeL (Brown et al. 2020) and Player of Games (Schmid et al. 2021) are the principled imperfect-info-search north stars but their belief-enumeration is **intractable** for a shuffled-library CCG — PoG's own escape hatch is to sample world states, i.e. fall back to determinization. AlphaZero/MuZero on `serialize()` would *amplify* the cheating-agent flaw (perfect-info planning over the opponent's revealed hand). MTG is Turing-complete in general (Churchill, Biderman & Herrick 2021) — optimal play is at least as hard as the Halting Problem — which justifies a *learned* policy over exact search and a *bounded* card pool, but does **not** make a bounded-pool *learning* problem undecidable.
**Maps to.** The env is fully steppable and deterministic given a seed (`SelfPlayEnv._build_game`), so determinization = re-roll opponent hand + reshuffle libraries + run the engine. Repurpose `ScriptedControlBot` as the rollout policy.
**Impact.** Useful first as a *non-cheating fixed baseline / data generator*, not the trainer. Lower priority now (needs a value net we can trust; ours is REINFORCE-trained over an inert LSTM).
**Effort/risk.** L/XL / High.

### Recommendation
**Primary track: B + C + A, in that priority of *importance* (and the order in the Phased Plan below).** They are cheap, literature-blessed, target the two root causes the data actually shows (broken signal + unanchored cycling) plus the horizon inflation, and require no new research. **Runner-ups to graft in:** the UNREAL win-predictor auxiliary head (E) — near-free, feeds the critic and gives you Φ for free; the persistent **KL-to-prior anchor** mechanism from AlphaStar (D) — adopt it even before full IL by anchoring to the scripted bot or an early frozen checkpoint; and TempoRL/AlphaStar-style learned "hold" head (A) once the hand-authored gate is validated. Defer IL, richer zones, and search until B+C+A move the scripted-bot win-rate.

---

## Phased Experimental Plan

Each experiment names the file/function, an ablation, a success metric on the `evaluate_policy.py` harness (win-rate vs random `WR_rand`, vs `ScriptedControlBot` `WR_bot`, vs a frozen reference checkpoint `WR_ref`, + sample efficiency = checkpoints/episodes to reach a `WR_bot` threshold), and an expected result. **All win-rates are seat-alternated with ≥400 games and 95% CIs.** `WR_rand` is retired as a progress metric after Phase 0 (it saturates by ep10); `WR_bot` and `WR_ref` are the real instruments.

### Phase 0 — Correctness & instrumentation (runnable this week)
**0a. Fix the zero-legal-action env bug.**
- *Hypothesis.* The `stuck` states (`evaluate_policy.py`) silently corrupt episodes/rewards and depress `WR_rand` below 50%.
- *Change.* In `sequential_env.py:_update_mask` (~line 605): if `not self._valid_mask.any()` and the game is not over, force `self._valid_mask[OFFSET_PASS]=True` and clear stale pending selections.
- *Control.* Re-run the random-vs-random sanity; count `stuck` before/after.
- *Metric.* `stuck` count → 0; `WR_rand` → 50% ± CI.
- *Expected.* `WR_rand` rises from 46.7% to ~50%; `stuck`→0.

**0b. Checkpoint/version hygiene.**
- *Hypothesis.* Architecture drift is why most checkpoints are unloadable (`_checkpoint_policy_metadata` returns `(None, False)`; `_policy_for_config` ignores all architecture args, lines 88–90 / 509–519; `evaluate_policy.py` skips legacy checkpoints).
- *Change.* Persist `encoder.output_dim` + layer sizes in the checkpoint payload and build the policy *from* that metadata in `_load_policy_state`.
- *Control.* Load an old checkpoint after the change.
- *Metric.* Old checkpoints load; eval ladder is reproducible.
- *Expected.* Loadability restored; prerequisite for any obs-dim change later.

**0c. Wire in `ScriptedControlBot` + opponent pool + persisted metrics.**
- *Hypothesis.* A fixed anchor + a pool converts the non-transitive ladder into a measurable curve and breaks cycling.
- *Change.* Fix `ScriptedControlBot` card names to `Drill Shot`/real creatures and its `env`-handle construction; add a scripted-bot opponent branch in `run_episode` (lines 587–605) and a matchup in `evaluate_policy.py`; set `last_checkpoint_opponent_prob≈0.3`, `random_checkpoint_opponent_prob≈0.2`; log `WR_bot` every checkpoint via `MetricsLogger`.
- *Control.* Re-evaluate the *existing* ep10/ep4100/ep4900 ladder against the fixed bot.
- *Metric.* A monotone-ish `WR_bot` curve replaces the non-transitive self-ladder; the cross-table no longer shows ep4900 < ep10 once the pool is on.
- *Expected.* Current checkpoints land at some flat `WR_bot` (likely ~50–60% — the scripted bot, once its branches are live, is a *live* bar). This is the new baseline every later phase is measured against.

### Phase 1 — Fix the learning signal (the highest-leverage edit)
**1a. Real GAE + γ<1.**
- *Hypothesis.* `advantages = returns - values` (γ=1, λ=1) is the maximal-variance corner; GAE with γ≈0.997, λ≈0.95 makes each gradient informative.
- *Change.* Rewrite `calculate_advantages` (362–374) to the backward GAE recursion; critic target = λ-return; add `gamma`/`gae_lambda` to config; add `reward`/`next_value`/`done` to `Transition`; stop the pre-advantage `random.shuffle`.
- *Ablation.* γ∈{1.0, 0.99, 0.997} × λ∈{1.0, 0.95}; the (1.0,1.0) cell reproduces today's trainer.
- *Metric.* `WR_bot` and `WR_ref` (vs a frozen Phase-0 checkpoint) rise; sample efficiency = episodes to `WR_bot`≥65%.
- *Expected.* Advantages stop being uniform ±1; the 770 forced passes get ≈0 advantage once the critic learns they don't move win-prob; `WR_bot` climbs above the Phase-0 flat line. Does not by itself fix cycling (Phase 0c does).

**1b. Potential-based shaping.**
- *Hypothesis.* Φ = w·tanh([life_diff, board_power_diff]) densifies the ~20 decision points, policy-invariantly.
- *Change.* In `run_episode`, store `shaping = γΦ(s′)−Φ(s)` per transition; feed as `rewards[t]` into the GAE recursion. Small weights; anneal toward 0.
- *Ablation.* shaping on/off; weight sweep; **verify `WR_bot` rises, not just Φ-return** (guards against proxy-hacking — invariance is asymptotic only).
- *Metric.* Sample efficiency improvement over 1a alone; `WR_bot`/`WR_ref` non-inferior.
- *Expected.* Faster convergence; must be applied *with* 1a (telescopes to a constant under γ=1).

**1c. Win-predictor auxiliary head (graft-in).**
- *Hypothesis.* The 64-dim bottleneck is starved on terminal ±1 alone; a per-step "will I win?" BCE head gives dense, label-free gradient and a better critic.
- *Change.* Add an aux head off the LSTM hidden in `RecurrentPPOEncoderPolicy.forward`; add `aux_coef*aux_loss` to the loss (line ~447).
- *Ablation.* aux on/off.
- *Metric.* Critic calibration (AUC of V vs outcome on held-out games); `WR_bot`.
- *Expected.* More stable representation and critic; partial plateau mitigation. Low risk (doesn't change the RL optimum).

### Phase 2 — Decision-point / timing-window env change
**2. SMDP collapse of forced passes.**
- *Hypothesis.* Collapsing ~770 forced passes shortens the credit chain ~30× and compounds with Phase 1.
- *Change.* `DecisionPointEnv` wrapper + `is_decision_point(self)` in `sequential_env.py`; loop `step(OFFSET_PASS)` until a non-Pass legal action / pending interaction / game end. Flag-gated; instant-aware predicate stubbed for future decks.
- *Ablation.* wrapper on/off, holding Phase-1 settings fixed.
- *Metric.* Episode length 900→~20–30; episodes-to-`WR_bot`≥70% (sample efficiency); `WR_ref` vs a Phase-1 checkpoint.
- *Expected.* Large variance reduction and faster, higher `WR_bot`. Reward-preserving under γ=1; correct under γ<1 via γ^k discounting.

### Phase 3 — Imitation warm-start (only after Phases 0–2 move WR_bot)
**3a. Fix data ingestion (blocking gate).** Replace the macOS-Alias `replay_data_public.FDN.PremierDraft.csv` stub with the real CSV; populate the Arena-ID cache; make `test_state_reconstructor.py` round-trip a known game. *Until this passes, do not train on this data.*
**3b. Value-head pretrain.** Train `V(obs)→P(game_won)` (BCE) — immune to the action mismatch; doubles as Φ. Metric: held-out AUC.
**3c. BC→IQL policy warm-start** in `rl/legacy/rl_self_play_ppo_lstm_il.py`: masked cross-entropy on the *slot-mappable* action axes (land/cast/attack/block only — priority is unlabeled), then IQL reweighting (τ≈0.8, β≈3; β=0 recovers BC).
**3d. Anchored self-play.** Init from 3c; add a **persistent KL-to-prior penalty** λ_KL·D_KL(π_SL‖π_θ) (annealed, never to 0) to the PPO loss; opponent pool = {current, frozen π_SL, 2–3 historical} via PFSP.
- *Hypothesis.* A human prior + KL anchor ends cycling and bootstraps macro play; it will **not** teach instant timing (snapshot limitation) and is bounded by perfect-info inflation + average human skill.
- *Metric.* `WR_bot`, `WR_ref` vs the best Phase-2 checkpoint; honest note that absolute skill is perfect-info-inflated.
- *Expected.* Reduced cycling, better macro play; no instant-timing competence.

### Phase 4 — Search (optional, later)
**4. Determinized IS-MCTS as a fixed baseline / data generator** (not the trainer): ~20–40 determinizations × few-hundred sims, adaptive budget (UCB resolves forced passes instantly), rollout = randomized `ScriptedControlBot`. Metric: `WR_bot`/`WR_ref` of the IS-MCTS bot itself, and whether distilling its games raises the policy's `WR_ref`. Prerequisite: an information-set observation encoding so search isn't cheating.

---

## Methodology Upgrades

- **Fixed eval protocol & baselines.** Retire `WR_rand` as a progress metric (saturates by ep10). Standard report = `WR_rand`, `WR_bot` (live `ScriptedControlBot`), `WR_ref` (≥2 *frozen* reference checkpoints), seat-alternated, ≥400 games. Every checkpoint logs `WR_bot` via `MetricsLogger`.
- **Opponent pools to detect non-transitivity.** Maintain a checkpoint pool and report the full **cross-table** (every checkpoint vs every other), not just neighbors — this is what surfaced ep4900 < ep10 and what FSP/PFSP then *fixes*. Turn on the `*_checkpoint_opponent_prob` knobs (currently default 0.0).
- **Seeds & CIs / significance.** ≥5 seeds per config; report mean ± 95% CI (Wilson interval for win-rates); A/B claims require non-overlapping CIs or a paired test on common game seeds (mirror the LOCM protocol: same seed, both seats played — Kowalski & Miernik 2023).
- **Checkpoint/version hygiene.** Persist architecture metadata (encoder output dim, layer sizes) in the checkpoint and rebuild policies *from* it — the **architecture-drift lesson** that made most checkpoints unloadable (`_checkpoint_policy_metadata`→`(None,False)`; `_policy_for_config` ignores architecture args). Freeze and version the encoder/policy interface before any obs-dim change, or the ladder breaks again.
- **Metric logging.** `MetricsLogger` is now in place — persist `episodes.csv`/`events.jsonl` per run from the start; historically ~no metric was persisted, which is why reproducibility broke.
- **Env-bug fixes.** The zero-legal-action `stuck` state (Phase 0a) is a correctness gate for every downstream number.
- **Broaden beyond the mono-red mirror.** The current deck has no instants, so it cannot stress the priority problem the project targets; introduce at least one **instant-speed** deck (so off-turn cast-vs-pass becomes a real ≥2-action decision) before claiming anything about "priority noise," and ideally a non-mirror matchup to expose strategic axes the mirror suppresses.

---

## Paper Plan

**Honest status.** There is **no positive learning result yet** — every checkpoint beats random instantly and the ladder is non-transitive. A paper today would be a negative-results-plus-fixes paper, which is only publishable once the fixes demonstrably work.

**Contribution (the defensible gap).** Three things no prior CCG-RL work has: (1) a **full-rules, Forge-script-compatible MTG RL environment that models the stack and instant-speed two-sided priority** — LOCM/SabberStone deliberately omit it (Kowalski & Miernik 2023; Hoover et al. 2020). (2) A **rigorous study of "priority noise"** — the long-horizon, mostly-forced-pass credit-assignment regime that uniquely arises from correctly modeling priority, and an SMDP decision-point method for it. (3) **In-game imitation from real 17lands human play** — existing MTG learning is *draft-pick imitation only* (Ward et al. 2021 [IEEE CoG]; Bertram, Fürnkranz & Müller 2024), so behavior-cloning *gameplay* in a full-rules engine then RL-fine-tuning (the Haluška & Schmid 2024 recipe, transplanted) is unexplored.

**Minimal publishable experiment set.**
1. The environment + a clean ablation that the **REINFORCE→GAE+γ<1+PBRS+BPTT** fixes produce monotone `WR_bot`/`WR_ref` gains where the current trainer cycles (Phases 1–2), with seeds/CIs.
2. The **SMDP decision-point collapse** as the named env-side contribution, with a sample-efficiency curve vs the flat-env baseline.
3. The **non-transitivity → FSP/league** result: cross-tables before/after the opponent pool, reproducing the PSRO pathology (Lanctot et al. 2017) in a full MTG engine and showing the population fix restores transitivity.
4. (Stretch) **17lands in-game IL warm-start** beating cold-start RL on sample efficiency.

**Positioning vs prior art.**
- *ByteRL / "Mastering Hearthstone" (Xiao, Zhang et al. 2023)* — the threat that masked autoregressive PPO + OSFP self-play already masters two-player CCGs. **Rebuttal:** their γ=1.0 is justified by ~100-step episodes (~+7% over γ=0.99); our episodes are ~9× longer, so that assumption breaks — and their game has no stack/priority.
- *LOCM / SCGAI corpus* — the threat that CCG AI is a solved competition genre. **Rebuttal:** solved via per-turn *search* with hard time budgets on a deterministic, priority-free, lane-based mini-game; full-rules MTG with priority is categorically harder and search-resistant (Turing-completeness; Churchill et al. 2021, stated carefully — undecidable in *general*, not for a bounded learning pool).
- *AlphaStar (Vinyals et al. 2019)* — supplies the recipe we adopt (SL prior, persistent KL anchor, League/PFSP), and the non-transitivity diagnosis.
- *ReBeL (Brown et al. 2020) / MuZero family (Schrittwieser et al. 2020; Stochastic MuZero, Antonoglou et al. 2022; Sampled MuZero, Hubert et al. 2021)* — positioned as the imperfect-info-search / planning frontier whose belief-enumeration (ReBeL) or perfect-info+determinism assumptions (MuZero) **do not transfer** to a shuffled-library CCG without falling back to determinization; hence deferred.

**Candidate venues.** IEEE CoG (the natural home — LOCM/Hearthstone/MTG lineage), AIIDE, AAMAS (the SMDP/credit-assignment framing), or an RL workshop at NeurIPS/ICML for the decision-point method.

**What must be TRUE first.** (a) At least one of `WR_bot`/`WR_ref` shows a **statistically significant monotone gain** under the fixed protocol — i.e., the learning signal fixes actually work. (b) The opponent pool **restores transitivity** (no more ep-N < ep-10). (c) The env bug is fixed and checkpoints are reproducible. (d) Ideally, an **instant-speed deck** so the "priority noise" contribution is demonstrated on a scenario where priority decisions actually exist, not only on the forced-pass mirror.

---

## Open Questions & Risks

1. **Does the SMDP collapse generalize past the forced-pass deck?** The trivial predicate works *because* this deck has no instants. The instant-aware β predicate (semantically gated, not |legal-actions|-gated) is genuinely uncertain and unbenchmarked; build conservative, then consider learning β (option-critic, Bacon, Harb & Precup 2017, or a TempoRL hold-head) — but only after validating the hand gate.
2. **Will GAE+γ<1+PBRS actually move `WR_bot`, or is the deck too shallow to reward better credit assignment?** A mono-red mirror may be near-solved by the trivial aggro line; the learning-signal fixes might show their value only on a deeper/instant deck. Risk: a null result that is really an environment-richness problem, not a method problem.
3. **Perfect-info inflation.** Every reported skill number is inflated by `serialize()` leaking both hands; info-set encoding is the fix but a separate workstream. Keep the caveat attached to every number and do not claim real-MTG strength.
4. **IL data integrity.** The CSV stub + starved Arena-ID cache mean reconstructed states are currently *wrong*; garbage-in would silently corrupt BC, the value head, and IQL advantages. Hard-gate Phase 3 on a round-trip fidelity test.
5. **17lands cannot teach the named problem.** Snapshot data has no priority granularity, so IL bootstraps macro play but is *silent on instant timing* — RL (with §A timing windows) must still learn the micro-decisions. Do not oversell the warm-start.
6. **BPTT may be load-bearing for the value head.** Until truncated-BPTT + burn-in lands, the recurrent critic can't integrate history, so GAE buys less than it should; if Phase 1 underperforms, suspect the inert LSTM before the advantage math.
7. **Compute and scope.** Search (ReBeL/PoG/full IS-MCTS) and large-scale league play are beyond current compute; the plan deliberately stays in the cheap, single-deck regime, which caps the ceiling. The honest near-term goal is *ending the cycling and demonstrating monotone learning*, not superhuman MTG.
8. **Reward-hacking under shaping.** PBRS invariance is asymptotic; a bad Φ (e.g., rewarding board power when racing/burning face is correct) can mislead finite-sample optimization. Keep ‖Φ‖ small, anneal it, and gate on `WR_bot` rising rather than Φ-return.
