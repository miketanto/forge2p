# Can an RL agent learn *Magic: the Gathering* intuition that transfers to cards it has never seen?

*A study in a clean-room, full-rules MTG engine (forge2p). 2026-06-02.*

> **TL;DR.** We tried to teach a reinforcement-learning agent the single most important
> idea in Magic strategy — Mike Flores' *"Who's the Beatdown?"*: the same Lightning Bolt is
> **face-burn when you're the aggressor** and **defensive removal when you're behind**, and
> the read flips with the board state. Our test of success was not win-rate but **transfer**:
> does intuition built on one card carry to a *different, never-seen* card with the same
> effect? We removed every excuse one at a time — gave the agent the card's *effect* (not its
> name), made it **name-blind** so it can't memorize identities, **pooled the board** into
> its decision so it can actually see the race, and **fixed the training distribution** with
> an engine-simulation oracle. Each fix taught us something. The decisive
> finding: for most of the study **the agent's card encoder was silently frozen at random
> initialisation** — every "representation" we added was a fixed random projection, and with
> it frozen the agent could only ever learn *one* fixed role (always-burn or always-remove),
> never the switch. The moment we trained the encoder with **backprop-through-time**, the
> switch emerged: on the corrected distribution the agent reaches **role-accuracy 0.96 (vs
> 0.50 for any fixed heuristic) and 96–99% win-rate**, and — because cards are name-blind —
> **the read transfers byte-identically to a card flavor it never trained on.** The
> contributions: (a) a reusable framework that **distinguishes genuine transferable intuition
> from brittle heuristics**, and (b) the result that here representation and data were never
> the wall — **learning was**, and fixing it (trainable encoder + BPTT) yields transferable
> "who's the beatdown" intuition.

---

## 1. Why this question

Card games are a natural testbed for *game understanding* because knowledge is supposed to
**compound**: once you understand "deal 3 damage to a target," a new card that also deals 3
damage should be easy. A human who has learned to time Lightning Bolt needs zero practice to
time Shock. If an RL agent has truly *understood* a card rather than *memorized* it, the same
should hold.

So we made **transfer the metric**, organized as a ladder:

| Level | What changes | What it isolates |
|---|---|---|
| L1 | wider board, same cards | scaling |
| L2 | different scenario, same cards | robustness to game structure |
| L3 | new card, *same* effect (Bolt → "Volt Strike") | name-independence |
| **L4** | different scenario **and** cards, same concept | does the *contextual* policy abstract? |
| **L5** | a never-seen card with a *partially-similar* effect vector | does the effect space interpolate? |

And we picked the hardest *contextual* skill we could make measurable: the **"who's the
beatdown" read** — using the *same* instant differently depending on whether you're racing or
defending.

## 2. The setup

- **Engine.** `forge2p` is a clean-room Python port of the *Forge* MTG engine: real stack,
  priority, combat, state-based actions, a 54-slot Gymnasium action space, PPO + LSTM policy.
- **The probe scenario, `race_read`.** A controlled board: the agent has one attacker + one
  Lightning Bolt; the opponent has two attackers. The agent's single pivotal choice is the
  Bolt's target — **face** (race) or **a creature** (interact) — and the *correct* choice
  depends on the race state.
- **The oracle is the engine.** "Correct" is never hand-coded. We **forward-simulate** each
  candidate line to the end of the game and see which wins. This labels every board, builds
  balanced train/test sets, and verifies every scenario gate.
- **No reward shaping.** Terminal ±1 only. The pressure to learn the read comes from the
  *data distribution* (a balanced mix of "racing" and "defending" boards), never from
  bespoke rewards — because shaping toward "board + life" would bias the agent against the
  many MTG win conditions that are *not* board-based (mill, combo, etc.).

### Metrics that tell intuition from a heuristic

A heuristic is a **constant** function of the state; intuition is a **contrast across
states**. So every headline metric is conditional, never an aggregate:

- **Δ (separation):** `P(remove | I'm behind) − P(remove | I'm ahead)`. A fixed rule → 0; a
  perfect read → 1.
- **role-accuracy:** balanced fraction of boards where the agent takes the role-correct action
  (burn when ahead, remove when behind). Fixed rule → 0.5; perfect read → 1.0.
- **balanced win-rate** vs the best fixed heuristic (which caps at ~0.5 on a balanced set).
- **counterfactual sweeps:** hold a board fixed, sweep one variable, and check the action
  flips near the true race-flip point — a *causal* probe, not a correlation.

The **beatdown index** `B = T_def − T_off` (turns-to-die minus turns-to-kill) makes "who's the
beatdown" a number: `B>0` you're the aggressor, `B<0` you're the control.

## 3. What we found, in order

### 3.1 Card *understanding* needs effect features and spell-conditioned targeting
The card encoder originally identified cards by a name-keyed embedding. We added a
**property-level effect signature** (deals-damage, amount, destroys, buff ±, bounce, exile) so
Bolt and Shock share features, and we discovered the policy was **spell-blind at target
time** — nothing in the observation said *which* spell it was resolving, so it learned a
single targeting habit and mis-fired it. Encoding the **pending spell** into the decision
fixed a stark **negative transfer**: an agent trained only on a buff (which targets your own
creature) was self-targeting Lightning Bolt **90%** of the time; with the pending-spell
context that dropped to **~20%**, and an agent that trained on both classes targeted damage→
enemy and buff→own *simultaneously* — which a spell-blind policy is architecturally incapable
of.

### 3.2 The transfer ladder: real *within-class* generalization, brittle *across* it
- **L3 (Bolt → "Volt Strike"):** byte-identical behavior — the effect descriptor works.
- **L5 (novel 5-damage card):** played identically to the trained 3-damage card — **within
  the damage class, novel cards generalize**.
- **L4 / L5 across classes:** a never-seen *buff* is targeted at the enemy (wrong) by a
  damage-trained agent — **no cross-class interpolation** without training on that class.

### 3.3 The "who's the beatdown" read: a wall, approached from four sides
This is the heart of the study. We tried, in sequence, to get the contextual *switch* to emerge:

1. **Single-flavor training** → a *partial* read on the training cards (Δ≈+0.21) that
   **did not transfer** (collapsed to ~0 on different cards): the read was tied to card
   identities.
2. **Multi-flavor + name-blind** (cards seen *only* by what they do): **transfer solved** —
   behavior became byte-identical across colors including a held-out one — **but the read
   vanished**: the agent collapsed to a flavor-invariant *heuristic* (always-burn), Δ=0.
   Removing the identity crutch also removed the capacity it had used to fit the partial read.
3. **Board-pool** (pool each board's card features into the decision context, because we found
   the board was never wired into the decision at all): the biggest jump — win-rate ~50%→70%,
   still fully transferable — but the gain was a **timing** skill (hold the removal, use it
   reactively) applied **universally**, *not* the role switch. Targeting stayed always-remove.
4. **Timing-aware oracle + corrected distribution.** Auditing with an oracle that models
   *held/reactive/defensive* lines revealed our training distribution was **mislabeled**: only
   ~⅓ of the "racing" boards genuinely *required* burning the face; the rest were winnable by
   good control play. We re-balanced the scenario to a true 50/50 of *must-race* vs
   *must-control*. The agent then learned the **opposite** fixed heuristic (always-burn) —
   role-accuracy still **0.5**. Whichever distribution we used, it collapsed to **one** role,
   never the switch, and the win-rate **oscillated** between the two heuristic basins.

### 3.4 The encoder was frozen the whole time
While preparing the backprop-through-time fix, we checked which parameters actually received
gradients during training. The answer: **the entire card encoder received zero gradient.**
The rollout stored a *detached* encoding and the update re-ran only a single LSTM step on top
of it — so every representation we'd added (effect descriptors, name-blindness, board-pool,
ownership flags, pending-spell) was a **fixed random projection**, and the recurrence was
never trained either. The downstream policy had been learning on random features the whole
time.

### 3.5 Backprop-through-time (training the encoder + the recurrence)
We made the observation **re-encodable from a snapshot** (verified bit-exact: re-encoding a
stored observation reproduces the live encoding to 0.0 difference), then rewrote the update to
**re-run the full encoder + LSTM over each episode sequence** with gradients threaded through
time. Encoder gradient went from `0.0` to real values; the encoder and recurrence now train.

> **BPTT result — the wall comes down.** Retraining name-blind + board-pool **+ BPTT** on the
> corrected (timing-aware) 50/50 distribution, the win-rate climbed **55 → 92 → 96 → 99%**
> over training (heuristic ceiling ≈ 50%). Measured against the timing-aware labels on a
> balanced set, the agent finally **switches roles**:
>
> | name-blind + board-pool + BPTT | P(face \| beatdown) | P(remove \| control) | role-acc | WR |
> |---|---|---|---|---|
> | red / green / blue / **white (held-out)** | **1.00** | **0.92** | **0.96** | **96%** — all identical |
>
> Δ ≈ 0.9 (vs 0 for every prior heuristic; oracle ceiling 1.0). It burns the face when it's
> the beatdown and removes the threat when it's the control — **and the read is byte-identical
> on the held-out white flavor it never trained on.** This is the result the whole study was
> chasing: a board-state-conditioned policy over the *same* card that **transfers to cards the
> agent has never seen.** The decisive ingredient was **training the encoder + backprop through
> time** — not any further change to representation or data.

## 4. What this adds up to

We eliminated, one lever at a time, every candidate bottleneck for the role switch:

| Lever | Status |
|---|---|
| Card *function* representation (effect descriptors) | ✓ in place |
| Card-identity invariance / transfer (name-blind) | ✓ solved |
| Board visible to the decision (board-pool) | ✓ in place |
| Spell-conditioned targeting (pending-spell) | ✓ in place |
| Correct, balanced training data (timing-aware oracle) | ✓ fixed |
| Trainable encoder + recurrence (BPTT) | ✓ fixed — **this was the missing piece** |

For most of the study the conditional role switch **resisted every representation and data
fix**: with the encoder frozen, the agent reliably learned *one* role (control *or*
aggression) and transferred it perfectly across cards, but never learned to **switch** —
collapsing into whichever fixed-role basin (~50% local optimum) the distribution favored. The
moment the encoder was trainable end-to-end (BPTT), the switch emerged: **role-accuracy 0.96,
96–99% win-rate, and byte-identical transfer to a held-out flavor.**

So the honest story is a sequence of necessary-but-insufficient ingredients culminating in a
sufficient one:
- **representation** (effect descriptors, name-blind, board-pool, pending-spell) — necessary
  for transfer and for *seeing* the relevant state, but on a *frozen random* encoder it only
  ever supported a fixed-role heuristic;
- **data** (a timing-aware engine oracle that correctly balances must-race vs must-control) —
  necessary so the objective actually rewards switching;
- **learning** (a trainable encoder + backprop-through-time) — the **sufficient** addition
  that finally let the policy become a genuine function of the board state.

The reusable contribution is the **measurement framework** — engine-as-oracle labels, balanced
role sets, conditional Δ / role-accuracy / counterfactual sweeps, and a 5-rung transfer
ladder — which is precisely what let us tell *"learned a transferable read"* from *"memorized
a heuristic that happens to score 50%."*

## 5. What's next
- **Curriculum over |B|** (start with unambiguous racing/defending boards, anneal to the
  pivotal middle) so the policy is pulled toward the switch instead of a basin.
- **Stronger exploration / entropy schedules** to escape single-role basins.
- **Color on open mana** for the complementary skill — *reading what the opponent represents*
  from untapped lands — kept deliberately separate from the card representation here.

## 6. Reproducibility
All scenarios, the oracle, the metrics, the transfer ladder, and the training flags
(`--name-blind`, `--board-pool`, `--bptt`, `--scenario race_read_mf`) live in `forge2p/rl/`
(`intuition.py`, `rl_self_play.py`, `training/rl_self_play_ppo_lstm_encoder.py`,
`metrics_logger.py`) with a green test suite. The design rationale and per-experiment numbers
are in [`INTUITION_FRAMEWORK.md`](INTUITION_FRAMEWORK.md); the engine/RL background is in
[`INSTANT_TIMING_PLAN.md`](INSTANT_TIMING_PLAN.md) and [`RESEARCH_PLAN.md`](RESEARCH_PLAN.md).
