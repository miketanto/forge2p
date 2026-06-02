# Contextual Instant-Timing as Game Intuition — Curriculum & Evaluation Framework

_Last updated: 2026-06-02._

> Publishable narrative write-up: [`INTUITION_STUDY.md`](INTUITION_STUDY.md) — the publishable, website-ready story of this whole investigation and its BPTT breakthrough.

## 0. Thesis & framing ("Who's the Beatdown?")

The research claim we want to be able to defend: **an RL agent learns a *role read* from
board state — "am I the beatdown or the control?" — and uses it to time/target the same
instant differently, and this contextual policy transfers to scenarios and cards it never
trained on.**

This is Flores' 1999 "Who's the Beatdown?" thesis operationalized: role *misassignment* is
the canonical losing mistake, and the same Lightning Bolt is *face burn when you're racing*
and *defensive removal when you're behind*. A fixed rule ("always hold removal") is a
heuristic; a board-state-conditioned switch is intuition. The framework is built to
**distinguish a context-free heuristic from a context-conditional policy, and to measure
whether that conditioning transfers.**

Two design commitments throughout:
- **No reward shaping.** Terminal ±1 only. The learning pressure for intuition comes from
  the *data distribution* (balanced roles), not the reward.
- **The oracle is the engine.** "Correct action" is never hand-derived; it is obtained by
  **forward-simulating each candidate line to terminal** and seeing which wins. This labels
  episodes, builds balanced sets, and verifies every gate (the way `trick_gate` was gated).

---

## 1. Curriculum progression (difficulty ramp, no shaping)

The ramp varies **what the scenario distribution demands**, not the reward.

### Stage 1 — Mechanism puzzles (have these)
`trick_gate`, `trick_gate_multi`, `trick_gate_mixed`. One correct line; teaches *that*
instants can be cast reactively and targeted by effect.
- **Role:** teach the mechanic. **Explicitly NOT intuition** — a fixed heuristic ("always
  pump-block") solves them. `trick_gate` is learnable; `trick_gate_mixed` is *not* (sparse-
  reward exploration). **Design rule learned: Stage-2 scenarios must be single-pivotal-
  decision** to stay learnable under ±1.

### Stage 2 — Role-contingent puzzles (the crux; new)
The **same hand**, but board/life state determines whether the correct play is aggressive
or reactive. Present **both roles in one balanced (~50/50) training distribution**, so:

| policy | wins beatdown eps | wins control eps | overall |
|---|---|---|---|
| always-aggressive (Bolt face) | ✓ | ✗ | ~50% |
| always-reactive (Bolt creature / hold) | ✗ | ✓ | ~50% |
| **reads the state** | ✓ | ✓ | **~100%** |

The no-shaping trick: averaged over a role-balanced distribution, the terminal-reward
gradient is *maximized only by a state-reading policy*. Heuristics cap at the larger role's
frequency (≈0.5 when balanced).

**Concrete Stage-2 family — `race_read` (single decision):**
- Agent: one clock creature (power `Ca`), one Lightning Bolt (3 dmg), lands. Life `La`.
- Opponent (AggroBot): one clock creature (power `Co`), life `Lo`. Both clocks swing.
- The agent spends its **one** Bolt: **face**, **opp-creature**, or **hold**. That single
  choice is the episode's pivot → learnable, but state-contingent.
- **Sampling:** `Ca,Co ∈ {2,3,4}`, `La,Lo ∈ {4..10}`, `on_play ∈ {agent,opp}`, independent.
- **Oracle labeling:** simulate all three lines to terminal; **keep only episodes where
  exactly one of {face, creature} wins**; **rebalance to 50/50** face-correct vs
  creature-correct. (Drop both-win/both-lose — they don't test the read.)
- By construction the correct target flips with the race; intuition is the only ≫50% policy.

**Anti-proxy requirement:** make the role depend on *multiple* features and decorrelate
them in the sampler, so no single feature (e.g. `life_diff`) is a sufficient statistic.
Verify (§6) that the agent's switch responds to board power, not just life.

### Stage 3 — Full self-play with instants (organic roles)
`mirror_timing` (and asymmetric variants) with an **opponent pool** (AggroBot + frozen past
selves), self-play. The role *emerges* turn-to-turn. This is where the Stage-2 read must
generalize to un-curated states.

**Curriculum wiring:** Stage 1 → warm-start Stage 2 → warm-start Stage 3 (`--resume-from`).
Headline isn't "WR up"; it's **does the Stage-2 contextual read survive into Stage-3 and
into transfer (§3)**.

---

## 2. Metrics: correlation/contrast, never aggregate

**Governing principle:** *a heuristic is a constant function of state; intuition is a
contrast across states.* Every metric is a **difference or correlation conditioned on board
state**. Report the aggregate too — and expect it to look like a coin flip while the
conditionals separate. That gap *is* the result.

**Decision-context logging.** At each agent instant-decision, record `(action_class ∈
{aggressive, reactive}, target, B, life_diff, board_diff, has_lethal)` where the
**beatdown index**:

```
T_off = ceil(opp_life / my_effective_clock)     # turns for me to kill them
T_def = ceil(my_life  / opp_effective_clock)    # turns for them to kill me
B     = T_def − T_off   (± a half-turn for on-the-play)
```
`B > 0` ⇒ I win the race ⇒ **beatdown** (be aggressive); `B < 0` ⇒ **control** (interact);
`B ≈ 0` ⇒ pivotal. `effective_clock` = sum of unblocked attacker power (board-power proxy).

**(M-A) Conditional separation** — the core scalar:
```
Δ = P(reactive | B<0) − P(reactive | B>0)
```
Intuition ⇒ Δ → +1; heuristic ⇒ Δ → 0. Wilson CIs on each conditional; require
**non-overlapping CIs and Δ ≥ 0.6**.

**(M-B) Logistic slope** — does behavior vary *smoothly* with the read:
```
P(reactive) = σ(β·(−B) + c) ;  intuition ⇒ β ≫ 0 (CI excludes 0)
```

**(M-C) Counterfactual decision boundary** — *the cleanest, causal probe.* Fix a base
board; **sweep one state variable** (e.g. `opp_clock`, add/remove an opp threat, `my_life`)
over a grid holding all else constant; query the **deterministic** policy at each grid point
and overlay the **oracle-correct** action.
- Intuition ⇒ P(aggressive) is a **monotonic sigmoid that flips near the true race-flip
  point** `B*=0` (require `|B*_policy| ≤ 1` turn).
- Heuristic ⇒ flat line (no flip).
- Run sweeps on **≥2 independent axes** (life *and* board power) to prove multi-feature
  reasoning, not a `life_diff` proxy.

**(M-D) Context-shifted targeting** — targeting analog of M-A:
```
P(Bolt→face | beatdown)  vs  P(Bolt→creature | control)
```
Reuses `target-appropriateness`, now **conditioned on B**.

**(M-E) Role-balanced WR vs the heuristic ceiling** — the bottom-line:
```
gain = WR_agent − max(WR_always-aggressive, WR_always-reactive, WR_always-face, WR_always-hold)
```
on a 50/50 role-balanced set. Intuition ⇒ `gain` ≥ threshold, non-overlapping CIs. On a
balanced set every fixed heuristic ≈ 0.5; beating the *best* of them is the operational
definition of "not a heuristic."

---

## 3. Transfer evaluation ladder

For **every** level the success criterion is that the **intuition metrics (M-A/B/C)** hold
on the transfer scenario — *not* merely that WR is decent.

| Level | Vary | Isolates | Status |
|---|---|---|---|
| **L1** | wider board, same scenario/cards (`trick_gate`→`trick_gate_multi`) | scaling to more objects | done (transfers only via curriculum) |
| **L2** | different scenario, same cards (`trick_gate`→`mirror_timing`) | survives a new game structure | done (neg-transfer pre-Phase-1; fixed) |
| **L3** | same scenario, new card *same* effect (Bolt→Volt Strike) | name-independence (effect descriptor) | done (identical behavior) |
| **L4** | **different scenario + different cards + same CONCEPT** | does the *contextual policy* transfer, abstracted from cards? | **new** |
| **L5** | **novel unseen card, partially-similar effect signature, zero-shot** | is the effect space a genuine semantic interpolation? | **new** |

**L4 — `green_read`.** A different deck (green creatures, new names/costs) in a
`race_read`-style role-contingent board. Split:
- **L4a** different card, *same* effect class (damage) — colorless/green burn, new names/stats.
- **L4b** different effect class (buff/bounce/destroy) — the contextual *timing* concept
  must transfer even though targeting polarity flips.
Success = M-A/M-C hold on `green_read` with **no training** on it.

**L5 — zero-shot novel card.** A card never in any training deck whose effect vector is an
**interpolation/extrapolation** of known ones (e.g. a 5-damage burn; or a hybrid
`deals_damage` + small `buff`). Measure whether contextual targeting/timing is correct
zero-shot — tests whether **nearby effect vectors → nearby behavior**.

---

## 4. What "correct" looks like (evidence bar)

**Genuine intuition — ALL must hold:**
1. **Aggregate uninformative, conditional separates:** aggregate reactive-rate ≈ base rate,
   but **Δ ≥ 0.6 non-overlapping CIs** (M-A) and **β CI excludes 0** (M-B).
2. **Causal boundary:** counterfactual sweeps flip near-optimally on **≥2 axes** (M-C).
3. **Beats the best fixed heuristic** on role-balanced WR (M-E), non-overlapping CIs;
   approaches the scripted-oracle ceiling.
4. **Transfers:** 1–2 hold at **L4** without training; **degrade gracefully at L5**.

**Brittle heuristic — signatures:** flat conditionals (Δ≈0, β≈0); flat counterfactual
sweeps; WR collapses to the heuristic ceiling on balanced sets; under transfer behavior is
*constant* (wrong half the time); or **negative transfer** (a training habit mis-firing on
new cards — the timing analog of the self-burn we already observed).

Headline figure: the **M-C counterfactual sweep** — agent P(aggressive) vs a swept state
axis, overlaid with the oracle boundary, for trained-agent vs best-heuristic vs oracle, on
both a training board *and* an L4 board. If the trained curve tracks the oracle on an L4
board it never trained on, that is the contribution.

---

## 5. Baselines & controls

Every metric is reported across this ladder, which brackets the trained agent:
- **Random** → lower bound (Δ≈0, β≈0, WR≈0.5).
- **Best fixed heuristic** (always-face / always-hold / always-creature) → the **bar to beat** (≈0.5 balanced).
- **Scripted oracle** (forward-sim correct action) → **upper bound** (Δ≈1, perfect boundary). Reuse it as the ceiling, not the trainer.
- **Trained Stage-1 / Stage-2 / Stage-3** → the curve of *when* intuition emerges.

Claim of intuition = trained agent **near the oracle and clearly above the best heuristic**
on Δ/β/M-E, holding at L4.

---

## 6. Pitfalls & guards

- **Single-feature proxy.** Decorrelate features in the sampler; require M-C flips on a
  **board-power axis with life held fixed**.
- **Distribution skew.** All headline metrics on **oracle-balanced 50/50** sets; report mix.
- **Exploration/learnability (the wall we hit).** Stage-2/L4 scenarios are **single pivotal
  decision**; verify learnability before reading a null as "no intuition."
- **Curriculum range overfit.** L4/L5 use **disjoint** ranges, names, colors, effect vectors.
- **Oracle fidelity.** Oracle = deterministic engine rollout under the **eval opponent**.

---

## 7. Implementation map

Already have: scenarios + variant plumbing, `evaluate_timing` (deterministic),
`TimingMetrics`, effect descriptors, **Phase-1 pending-spell encoding** (prerequisite).

New components:
1. **`race_read` / `green_read` generators** with oracle-label + 50/50 rebalance + gate-verify.
2. **Beatdown-index logging** in `TimingMetrics` (compute `B`, `board_diff` per decision).
3. **Conditional/correlation metric module** (Δ, logistic β, Wilson CIs).
4. **Counterfactual sweep harness** (fix a serialized board, mutate one field, re-query the
   deterministic policy) — the M-C tool; most novel/reusable.
5. **Oracle & heuristic reference policies** for the §5 ladder.
6. **L4/L5 decks** (green/recolored cards; an unseen-effect card).

---

## 8. Paper framing

"**Emergent role-based reasoning in a full-rules MTG agent.**" The contribution is not a
win-rate; it is evidence that the agent forms a *who's-the-beatdown* read — a board-state-
conditioned policy over the *same* instant — shown by (a) state-conditional separation and
causal decision boundaries a fixed heuristic cannot produce, and (b) **transfer of that
conditioning to unseen scenarios and unseen cards** via an effect-semantic representation.
The negative results are part of the story: heuristics and spell-blind encoders fail
predictably (negative transfer), and forced multi-step puzzles expose the exploration
limit — so intuition is taught by *distribution design*, not reward engineering.

---

## Phase A result: multi-flavor damage training (2026-06-02)

`scenario="race_read_mf"` randomizes card identities (red/green/blue; white held out) per
episode, same 3-damage effect — testing whether removing the card-identity crutch forces
an effect+board READ. Trained from scratch (3000 ep, then 6000 ep), eval per flavor:

| agent | red Δ | green Δ | blue Δ | white(held-out) Δ | behavior |
|---|---|---|---|---|---|
| race_scratch (1-flavor, red) | +0.21 | 0.00 | +0.35 | 0.00 | read on red/blue, collapses elsewhere |
| race_mf (3000 ep) | 0.00 | +0.21 | 0.01 | 0.00 | read on green only (uneven) |
| **race_mf6k (6000 ep)** | **0.00** | **0.00** | **0.00** | **0.00** | **always-bolt-face on EVERY flavor** |

**Finding: data randomization removes card-identity dependence but does NOT induce a
transferable read — with the current architecture the agent satisfies the balanced
objective with a flavor-INVARIANT HEURISTIC (always-face), not a flavor-invariant read.**
At 6000 ep WR plateaus at ~50% and behavior is identical across all flavors incl. held-out
white (Δ=0 everywhere). So the agent traded the single-flavor "partial read that doesn't
transfer" for a "no-read that does transfer" (invariant mediocrity). L5 confirms: novel
damage card -> always-face; novel buff -> mostly enemy.

**Implication:** the balanced-distribution pressure is necessary but NOT sufficient. The
per-name card embeddings let the agent represent flavor-specific behaviors OR collapse to a
simple invariant heuristic; neither path is the read. Inducing a genuine read needs the
**architecture** change (Phase 3): relational effect×target scoring and/or downweighting
the name embedding so the effect vector + board state is the *easiest* way to satisfy the
objective — not just more/randomized data.

---

## Name-blind result: transfer SOLVED, read still missing (2026-06-02)

Per the directive "see cards by what they do, not their name", `use_name_embedding=False`
(`--name-blind`) drops the name-keyed card embedding so a card is purely its functional
descriptor (effect + stats + targets + ownership). Trained multi-flavor (4000 ep).

| name-blind agent, per flavor | Δ | role-acc | WR |
|---|---|---|---|
| red / green / blue / white(held-out) | 0.00 | 0.50 | 28% (ALL identical) |

**Two problems cleanly separated:**
1. **Transfer / card-invariance — SOLVED.** Behavior is byte-identical across all flavors
   incl. held-out white (the agent literally cannot tell same-function cards apart). The
   L4a card-identity overfitting is gone; "knowledge compounds across cards" is now
   structurally guaranteed for same-function cards. Color stays out (identity confound
   here; belongs on open mana later).
2. **Learning the READ — still unsolved.** Δ=0 everywhere: it collapses to always-face.
   Name-blindness removed the per-flavor crutch AND the capacity the single-flavor agent
   used to fit its partial read (Δ=0.21). With only descriptor + globals it can't infer
   the race/beatdown state and defaults to the heuristic.

**Next lever (NOT a polarity hardcode):** the beatdown read requires comparing clocks vs
life — `T_off=ceil(opp_life/my_clock)` vs `T_def=ceil(my_life/opp_clock)` — which the
current global features (raw life totals + mana; board only as per-slot stats) make hard
to compute. Add **board-state SENSORY features to the global** (life_diff, my_board_power,
opp_board_power, clock ratio) so the race state is *readable*. These are inputs a human
sees, not a polarity rule (the agent still must learn how to use them, and that own/enemy
polarity can be overridden by board state). Then retrain name-blind and re-check Δ/β/M-C.

---

## Corrected-distribution retrain: the switch still doesn't emerge — learning is the bottleneck (2026-06-02)

Retrained name-blind + board-pool on the TIMING-AWARE 50/50 distribution (widened box:
64 true-face / 986 true-creature cells). WR oscillated (20→52→1→49%) and the final agent
collapsed to **always-FACE**:

| race_mf_pool_tw vs timing-aware labels (red & held-out white, identical) | casts | WR |
|---|---|---|
| true-face (64) | face 64/64 | 100% |
| true-creature (64) | face 64/64 | 0% |
| | | role-acc **0.50** |

Compare the OLD (mislabeled) distribution, which produced always-CONTROL (role-acc 0.50,
100% on control / 0% on face). So **whichever distribution we use, the agent collapses to
ONE fixed role-heuristic — never the conditional switch** (which would give role-acc→1.0,
WR→100% on both). The unstable WR is it oscillating between the two heuristic basins
(face vs control), never settling on the state-conditional policy.

**This isolates the bottleneck.** We have now eliminated, one by one:
- representation of card function (effect descriptors), card-identity invariance (name-blind),
  board awareness (board-pool), and pending-spell conditioning (Phase 1) — all in place;
- and the data distribution (timing-aware true 50/50) — correct.
Yet the "who's the beatdown" *role switch* still does not emerge. The remaining bottleneck
is the **learning algorithm / credit assignment**: the two flat heuristics are each ~50%
local optima on the balanced set, and sparse-terminal PPO (with the inert LSTM) oscillates
between them rather than climbing to the switch (~100%). Next levers are about LEARNING, not
representation or data: e.g. a curriculum over |B| (start with extreme, unambiguous
beatdown/control cells, anneal to pivotal ones), real BPTT, or stronger exploration — all
without reward shaping.

---

## BREAKTHROUGH: the encoder was frozen — train it (+BPTT) and the role switch emerges (2026-06-02)

While preparing the BPTT fix we found that the **entire card encoder received zero gradient**
during training (verified: encoder params `.grad is None`; only the LSTM core/slot_net/value
trained). The rollout stored a *detached* encoding and the update re-ran one LSTM step on top,
so every representation change (effect descriptors, name-blind, board-pool, is_mine,
pending-spell) was a **fixed random projection**, and the recurrence was never trained.

Fix: made the observation **re-encodable from a snapshot** (verified bit-exact, 0.0 diff) and
added **truncated BPTT** (`--bptt`): the update re-runs encoder+LSTM over each episode
sequence with gradients threaded through time → trains the encoder AND backprops the
recurrence (encoder grad 0.0 → 0.71).

Retrained name-blind + board-pool **+ BPTT** on the timing-aware 50/50 distribution:

| WR over training | role-acc | P(face\|beatdown) | P(remove\|control) | transfer (held-out white) |
|---|---|---|---|---|
| 55 → 92 → 96 → **99%** | **0.96** | 1.00 | 0.92 | **byte-identical** |

vs every prior agent at role-acc **0.50** (fixed heuristic). **The "who's the beatdown" role
switch finally emerged AND transfers to a card flavor the agent never trained on.** Conclusion:
representation and data were necessary but not sufficient; the **frozen encoder / no-BPTT
learning** was the actual wall. Full narrative: [`INTUITION_STUDY.md`](INTUITION_STUDY.md).
