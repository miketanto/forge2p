# RL Training Strategy: Handling Priority Noise in MTG

**Date:** 2025-02-22
**Status:** Discussion / Pre-implementation

---

## 1. Current Engine State

### Cards & Mechanics
- **~27 registered cards** across creatures, instants, sorceries, enchantments, artifacts, tokens
- **Full 13-phase turn cycle** (UNTAP → DRAW → MAIN1 → COMBAT_PHASES → MAIN2 → CLEANUP)
- **Complete combat system** with keywords: Flying, Reach, First Strike, Double Strike, Trample, Deathtouch, Menace, Haste, Defender, Flash, Hexproof, Indestructible
- **Event-driven architecture:** 11 event types, triggered abilities, replacement effects, static/continuous effects, state-based actions
- **Mana system:** WUBRG + generic + X costs + Kicker + Flashback
- **Card script parser** reads Forge `.txt` format
- **~849 tests** across 26+ test files

### RL System

| Aspect | Current State |
|--------|--------------|
| **Action Space** | 54 discrete slots (10 hand + 20 my board + 20 opp board + 4 meta) |
| **Observation** | ~2656-dim: 64 global features + 54 x 48-dim slot embeddings |
| **Policy** | LSTM(64->128) -> context projection -> per-slot scoring |
| **Reward** | Sparse terminal only: +/-1 at game end |
| **Training** | PPO with action masking, 4 epochs/batch, entropy regularization |
| **Opponents** | Self-play or ScriptedControlBot heuristic |
| **Game length** | ~900 steps typical, ~40-100 "turns" |

---

## 2. The Priority Problem

### The Numbers

From actual trajectory data on a typical game:

| Action Type | Count | Percentage |
|------------|-------|------------|
| **Pass priority** | 776 | **85.8%** |
| Mana payment | 58 | 6.4% |
| Spell casting | 30 | 3.3% |
| Land plays | 18 | 2.0% |
| Attacks | 14 | 1.5% |
| Blocks | 8 | 0.9% |
| **Total steps** | **~904** | |

**~86% of all game steps are "pass priority."** Only ~14% are meaningful decisions.

### Why This Kills Training

1. **Credit assignment collapse.** Terminal +/-1 reward spread across ~900 steps where 86% are identical "pass" actions. Signal-to-noise ratio for actual decisions is abysmal.

2. **Temporal distance.** A turn-3 creature play that wins on turn 8 is separated by hundreds of pass steps. Even LSTM gradients degrade over that distance.

3. **Value function instability.** Nearly identical observations across consecutive passes within a phase cycle. The value function struggles to differentiate "waiting" states.

4. **Exploration inefficiency.** The agent spends most exploration budget on states where pass is forced (masking already handles this) rather than exploring strategic choices.

---

## 3. The Instant Problem (Why Naive Compression Fails)

The obvious fix — "auto-pass when only 1 legal action" — breaks when the player holds **any instant** (Lightning Bolt, Giant Growth, Cancel).

With an instant in hand, the player has >=2 legal actions at **every single priority window**:
1. Cast the instant
2. Pass priority

So for a player holding 1 Bolt, compression does almost nothing — they still face "cast or pass?" at every one of ~776 priority windows. The correct answer is "pass" ~99% of the time because **timing matters enormously**:

- Bolt opponent's creature **in response to** their Giant Growth = 2-for-1
- Bolt on your own main phase for no reason = waste of timing advantage
- Giant Growth **during combat** after blocks = blowout
- Giant Growth on main phase = telegraphed, opponent adjusts blocks

The agent must learn that "having the option" != "exercising the option." But PPO sees 770 "pass with Bolt in hand" and 1 "cast Bolt" step, all with the same terminal reward.

---

## 4. Proposed Approaches

### Approach A: Timing Windows (Environment Restructure)

Restrict when instants can be cast to strategically relevant windows only:

```
Full MTG:     Instants castable at any priority point (~50/turn)
Simplified:   Instants castable at specific windows (~4-5/turn)
```

**Relevant windows:**
1. In response to opponent's spell (on the stack)
2. During declare blockers (combat tricks)
3. During opponent's end step (mana efficiency)
4. During your own main phase (default)

**Trade-off:** Not "real" MTG, but captures 95%+ of strategically relevant instant timing. Even expert humans rarely use priority at obscure points.

### Approach B: React Windows (Decision Phase Abstraction)

Restructure the environment into decision phases:

```
Turn flow:
  MAIN1:        Play lands, cast creatures/sorceries, cast instants
  COMBAT:       Declare attackers -> [React] -> Declare blockers -> [React] -> Damage
  MAIN2:        Same as MAIN1
  OPPONENT_END: [React window for instants]
```

A "React window" only opens when:
- Player holds instants AND has mana to cast them
- Something just happened worth responding to

If neither condition is met, auto-close. Collapses dozens of passes into 3-5 decisions/turn.

### Approach C: Factored Action Space (Separate "What" from "When")

Split policy into two heads:

```
Head 1 (Strategic): What to do (cast Bolt, play land, attack, pass turn)
Head 2 (Timing):    When to do it (now, in response, during combat, end step)
```

Environment only queries Head 1 during main phases / combat. Head 2 only queried when agent commits to casting an instant.

**Advantage:** Agent isn't re-evaluating "should I Bolt?" 50x/turn. Decides once "I want to Bolt this turn" and separately learns timing.

### Approach D: Hold-or-Play Framing

During main phase, agent can "queue" an instant with a timing preference:

```
For each instant in hand:
  - Don't cast this turn
  - Cast now (main phase)
  - Hold for combat trick
  - Hold for response to opponent's spell
```

Turns repeated binary choice into a single categorical choice per instant per turn.

### Approach E: Phase Compression (Baseline, Limited)

Auto-pass when only 1 legal action. Helps when no instants in hand. Reduces empty phases (UNTAP, DRAW, etc.) but doesn't solve the instant problem.

**Still worth implementing** as baseline — reduces game length for the ~50% of states where the player has no instants.

### Approach F: Decision-Point PPO (Training-Level Fix)

Only include non-pass actions in PPO loss. Passes are "automatic" and don't contribute to gradient.

- LSTM still processes all steps (state tracking)
- Gradients only flow from decision points
- Value loss also focused on decision steps

**Advantage:** Compatible with full game simulation. Focuses learning on meaningful decisions.
**Disadvantage:** Value function still needs accuracy at all states for advantage estimation.

### Approach G: Turn-Level Temporal Difference

Compute game state value at start of each turn. Train value function on turn-level TD:

```
V(turn_3) should predict r + gamma * V(turn_4)
```

Priority passes within a turn don't generate separate TD targets. Only actual state changes create training signals. Policy operates at action level, critic at "state change" level.

### Approach H: MCTS + Neural Network (AlphaZero-style)

Use MCTS with learned value/policy network. Tree search handles sequential priority by simulating forward.

**Blocker:** MTG has hidden information (hands, library order). Would need Information Set MCTS (IS-MCTS). Very expensive. Major architecture change.

### Approach I: Transformer Architecture (Replace LSTM)

Attend over sequence of decision points only (or full sequence with learned position encoding for pass vs. decision).

Better long-range credit assignment via attention. Higher compute cost. Doesn't solve fundamental data efficiency.

---

## 5. Recommended Phased Strategy

### Phase 1: Timing Windows + Phase Compression (High Impact, Medium Effort)

Combine Approaches A/B/E:

1. **Auto-pass** through phases where player has 0 instants and no meaningful action (pure compression).
2. **Define 4-5 timing windows** per turn where instants matter. Outside these windows, auto-pass even with instants in hand.
3. This reduces effective episode length from ~900 to ~50-100 steps.

**Target windows:**
- Your main phases (MAIN1, MAIN2)
- In response to opponent's spell on stack
- After blockers declared (combat tricks)
- Opponent's end step

### Phase 2: Decision-Point Training (Medium Effort)

Modify PPO loop:
- Flag each step as "decision" vs "auto"
- Weight decision steps more heavily in loss
- LSTM runs on full sequence for state tracking
- Gradients focused on decision points

### Phase 3: Careful Reward Shaping (Medium Effort)

Add potential-based shaping (provably policy-invariant):
```
shaped_reward = gamma * Phi(s') - Phi(s)
```
Where Phi = simple heuristic (life + board power). Doesn't change optimal policy but helps early convergence.

### Phase 4: Architecture Improvements (High Effort, Later)

Once data pipeline is efficient:
- Transformer / attention over past decision points
- Factored action space for timing decisions
- Curriculum from simplified -> full priority

---

## 6. Key Design Tension

**Fidelity vs. Tractability:**

| Level | Priority Model | Steps/Game | Instant Timing | Training Difficulty |
|-------|---------------|------------|----------------|-------------------|
| Full MTG | Every priority point | ~900 | Perfect | Nearly intractable |
| Timing Windows | 4-5 per turn | ~50-100 | 95% accurate | Tractable |
| No Instants | Main phases only | ~30-50 | None | Easy |

**Recommended starting point:** Timing Windows. This captures the vast majority of strategic depth while making training feasible. Full priority can be added as curriculum fine-tuning once the agent has strong fundamentals.

---

## 7. Open Questions

1. **How faithful to real MTG priority do we need the agent to be?** If the goal is "plays well" rather than "plays optimally at every obscure priority point," timing windows are sufficient.

2. **Should shaped rewards encode heuristics?** Risk of reward hacking vs. benefit of faster convergence. MTG has many situations where losing life/cards is correct (aggro vs. control).

3. **Hidden information handling.** Opponent's hand and deck order are hidden. Current observation doesn't encode uncertainty. Options: partial observability (POMDP), belief state estimation, or ignore (assume perfect information during training, imperfect during play).

4. **Curriculum strategy.** Start with creatures-only (no instants), add sorceries, then instants with timing windows, then full priority? Or jump straight to timing windows?

5. **Self-play vs. scripted opponents.** Self-play risks mode collapse early. Scripted bot provides stable baseline but caps skill ceiling. Mixed schedule?

---

## 8. Implementation Notes

### Files to Modify

- `python/src/forge2p/sequential_env.py` — Add compressed mode, timing windows
- `python/src/forge2p/rl/training/rl_self_play_ppo_lstm_encoder.py` — Decision-point training
- `python/src/forge2p/rl/rl_self_play.py` — Timing window configuration
- New: `python/src/forge2p/timing_windows.py` — Define when instants are allowed

### Existing Mechanisms That Help

- **Action masking** already prevents illegal moves (reduces 54 -> 5-20 per step)
- **Monotonic attacker selection** prevents permutation explosion
- **Deterministic scenarios** in SelfPlayEnv reduce draw variance
- **ScriptedControlBot** provides stable training target
