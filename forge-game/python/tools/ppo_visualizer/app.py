from __future__ import annotations

import pathlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import copy
import json

import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from forge2p.phase import PhaseType
from forge2p.rl_self_play import (
    DEVICE,
    SelfPlayEnv,
    _build_observation_encoder as _build_fixed_encoder,
    _set_active_encoder,
    encode_action,
    extract_features,
)
from forge2p.rl_self_play_ppo_lstm import RecurrentPPOPolicy
from forge2p.rl_self_play_ppo_lstm_encoder import (
    ACTION_FEATURE_DIM,
    RecurrentPPOEncoderPolicy,
    _build_observation_encoder as _build_e2e_encoder,
)
from forge2p.zone import ZoneType

app = FastAPI(title="Forge PPO Visualizer", version="1.0")

_CARD_DESCRIPTOR_LABELS = [
    "cmc",
    "power",
    "toughness",
    "power_plus",
    "power_minus",
    "can_attack",
    "can_block",
    "is_creature",
    "is_land",
    "produces_mana",
    "tapped",
    "summoning_sick",
    "damage",
    "counter_total",
    "targets_player",
    "targets_creature",
]


@dataclass
class PendingEvaluation:
    actions: Sequence[str]
    logits: torch.Tensor
    probs: torch.Tensor
    value: torch.Tensor
    acting_player: int


@dataclass
class SessionState:
    env: SelfPlayEnv
    policies: Dict[int, torch.nn.Module]
    observation: dict
    info: dict
    hidden_states: Dict[int, Tuple[torch.Tensor, torch.Tensor]]
    deterministic: bool
    step_index: int
    encoder: Optional[object]
    policy_types: Dict[int, str]
    policy_labels: Dict[int, str]
    show_encoder_debug: bool
    human_player: Optional[int] = None
    awaiting_human: bool = False
    trajectory: List[Dict[str, object]] = field(default_factory=list)
    pending: Optional[PendingEvaluation] = None
    seed: int = 0


class StartRequest(BaseModel):
    policy_path: str
    seed: int = 7
    deterministic: bool = False
    cache_zone_embeddings: bool = False
    opponent_policy_path: Optional[str] = None
    human_player: Optional[int] = None
    include_encoder_debug: bool = False


class StepRequest(BaseModel):
    action: Optional[str] = None
    mode: Optional[str] = None  # "greedy", "sample"


_SESSION: Optional[SessionState] = None
_LAST_TRAJECTORY: Optional[Dict[str, object]] = None


def _html_page() -> str:
    return """<!DOCTYPE html>
<html lang=\"en\">
<head>
<meta charset=\"utf-8\" />
<title>Forge PPO Visualizer</title>
<style>
body { font-family: Arial, sans-serif; margin: 2rem; }
fieldset { margin-bottom: 1.5rem; }
table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
th, td { border: 1px solid #cccccc; padding: 0.4rem; text-align: left; }
.zone-list { display: flex; gap: 1.5rem; margin-top: 1rem; }
.zone-list > div { flex: 1; }
.zone-title { font-weight: bold; margin-bottom: 0.5rem; }
tbody tr.highlight { background-color: #f0f8ff; }
button { margin-right: 0.5rem; }
#status { margin-top: 1rem; font-weight: bold; }
</style>
</head>
<body>
<h1>Forge PPO Visualizer</h1>
<form id=\"start-form\">
<fieldset>
<legend>Start Session</legend>
<label>Policy checkpoint path<br /><input id=\"policy-path\" name=\"policy-path\" size=\"60\" required /></label><br />
<label>Opponent policy path (optional)<br /><input id=\"opponent-policy-path\" name=\"opponent-policy-path\" size=\"60\" /></label><br />
<label>Seed<br /><input id=\"seed\" name=\"seed\" type=\"number\" value=\"7\" /></label><br />
<label><input id=\"deterministic\" name=\"deterministic\" type=\"checkbox\" /> Deterministic policy</label><br />
<label><input id=\"cache\" name=\"cache\" type=\"checkbox\" /> Cache zone embeddings</label><br />
<label><input id=\"encoder-debug\" name=\"encoder-debug\" type=\"checkbox\" /> Show encoder debug info</label><br />
<fieldset>
<legend>Human player</legend>
<label><input type=\"radio\" name=\"human-player\" value=\"\" checked /> None (watch policies)</label><br />
<label><input type=\"radio\" name=\"human-player\" value=\"1\" /> Control Player 1</label><br />
<label><input type=\"radio\" name=\"human-player\" value=\"2\" /> Control Player 2</label><br />
</fieldset>
<button type=\"submit\">Start Session</button>
</fieldset>
</form>
<div id=\"state\"></div>
<div id="controls" style="display:none;">
<button id="step-greedy">Step (greedy)</button>
<button id="step-sample">Step (sample)</button>
<button id="step-selected">Step (selected action)</button>
<label>Choose action:
<select id="action-select"></select>
</label>
</div>
<div id=\"status\"></div>
<script>
const stateDiv = document.getElementById('state');
const statusDiv = document.getElementById('status');
const controlsDiv = document.getElementById('controls');
const actionSelect = document.getElementById('action-select');

async function startSession(event) {
  event.preventDefault();
  statusDiv.textContent = 'Starting session...';
    const humanSelection = document.querySelector('input[name="human-player"]:checked');
    const humanValue = humanSelection ? humanSelection.value : '';
    const payload = {
        policy_path: document.getElementById('policy-path').value,
        opponent_policy_path: document.getElementById('opponent-policy-path').value || null,
        seed: parseInt(document.getElementById('seed').value || '7', 10),
        deterministic: document.getElementById('deterministic').checked,
        cache_zone_embeddings: document.getElementById('cache').checked,
        human_player: humanValue === '' ? null : parseInt(humanValue, 10),
        include_encoder_debug: document.getElementById('encoder-debug').checked
    };
  const response = await fetch('/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  if (!response.ok) {
    const text = await response.text();
    statusDiv.textContent = 'Error: ' + text;
    stateDiv.innerHTML = '';
    controlsDiv.style.display = 'none';
    return;
  }
  const data = await response.json();
  renderState(data);
  controlsDiv.style.display = 'block';
  statusDiv.textContent = 'Session ready.';
}

document.getElementById('start-form').addEventListener('submit', startSession);

document.getElementById('step-greedy').addEventListener('click', () => stepWithMode('greedy'));
document.getElementById('step-sample').addEventListener('click', () => stepWithMode('sample'));
document.getElementById('step-selected').addEventListener('click', () => stepWithMode('selected'));

async function stepWithMode(mode) {
  statusDiv.textContent = 'Advancing...';
  const payload = {};
  if (mode === 'sample') {
    payload.mode = 'sample';
  } else if (mode === 'greedy') {
    payload.mode = 'greedy';
  } else if (mode === 'selected') {
    payload.action = actionSelect.value;
  }
  const response = await fetch('/step', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  if (!response.ok) {
    const text = await response.text();
    statusDiv.textContent = 'Error: ' + text;
    return;
  }
  const data = await response.json();
  renderState(data);
  if (data.finished) {
        let statusHtml = 'Episode finished. Winner: ' + (data.winner || 'None');
        if (data.trajectory_download) {
            statusHtml += ' | <a href="' + data.trajectory_download + '" download>Download trajectory (.jsonl)</a>';
        }
        statusDiv.innerHTML = statusHtml;
    controlsDiv.style.display = 'none';
  } else {
        statusDiv.textContent = 'Step ' + data.step + ' processed.';
  }
}

function renderState(data) {
  if (data.actions && data.actions.length > 0) {
    actionSelect.innerHTML = '';
    data.actions.forEach((entry, idx) => {
      const option = document.createElement('option');
      option.value = entry.action;
      option.textContent = '[' + idx + '] ' + entry.action;
      actionSelect.appendChild(option);
    });
  }
  let html = '<h2>Game State</h2>';
  html += '<p>Step ' + data.step + ' | Turn ' + data.turn + ' | Phase ' + data.phase + '</p>';
    if (data.priority_player) {
        const policyLabel = data.priority_player.policy ? ' | Policy: ' + data.priority_player.policy : '';
        html += '<p>Priority: ' + data.priority_player.name + ' (P' + data.priority_player.id + ')' + policyLabel + '</p>';
    } else {
        html += '<p>Priority: (none)</p>';
    }
  html += '<p>Predicted value: ' + data.value.toFixed(4) + '</p>';
  if (data.last_action) {
    html += '<p>Last action taken: ' + data.last_action.action + ' (prob ' + data.last_action.probability.toFixed(4) + ')</p>';
  }
    if (data.auto_actions && data.auto_actions.length > 0) {
        html += '<h3>Auto-advanced actions</h3><ol>';
        data.auto_actions.forEach((entry, idx) => {
            html += '<li>[' + idx + '] ' + entry.action + ' (prob ' + entry.probability.toFixed(4) + ')</li>';
        });
        html += '</ol>';
    }
  if (data.players) {
    html += '<h3>Players</h3><ul>';
    data.players.forEach(p => {
            const playerPolicy = p.policy ? ' | Policy: ' + p.policy : '';
                        html += '<li>' + p.name + ' (P' + p.player_id + '): ' + p.life + ' life, hand ' + p.hand_size + ', battlefield ' + p.battlefield_size + playerPolicy + '</li>';
                        if (p.hand || p.battlefield || p.graveyard) {
                                html += '<div class="zone-list">';
                                html += '<div><div class="zone-title">Hand</div><ul>';
                                (p.hand || []).forEach(card => { html += '<li>' + card + '</li>'; });
                                html += '</ul></div>';
                                html += '<div><div class="zone-title">Battlefield</div><ul>';
                                (p.battlefield || []).forEach(card => { html += '<li>' + card + '</li>'; });
                                html += '</ul></div>';
                                html += '<div><div class="zone-title">Graveyard</div><ul>';
                                (p.graveyard || []).forEach(card => { html += '<li>' + card + '</li>'; });
                                html += '</ul></div>';
                                html += '</div>';
                        }
    });
    html += '</ul>';
  }
  if (data.actions && data.actions.length > 0) {
    html += '<h3>Action logits</h3><table><thead><tr><th>#</th><th>Action</th><th>Logit</th><th>Probability</th></tr></thead><tbody>';
    data.actions.forEach((entry, idx) => {
      const highlight = data.last_action && data.last_action.action === entry.action ? ' class="highlight"' : '';
      html += '<tr' + highlight + '><td>' + idx + '</td><td>' + entry.action + '</td><td>' + entry.logit.toFixed(4) + '</td><td>' + entry.probability.toFixed(4) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
    if (data.encoder_debug && data.encoder_debug.length > 0) {
        html += '<h3>Encoder debug</h3>';
        data.encoder_debug.forEach(player => {
            html += '<div><strong>' + player.name + ' (P' + player.player_id + ')</strong>';
            const renderZone = (zoneName, cards) => {
                if (!cards || cards.length === 0) {
                    html += '<p>' + zoneName + ': (empty)</p>';
                    return;
                }
                html += '<details><summary>' + zoneName + ' (' + cards.length + ' cards)</summary>';
                html += '<ul>';
                cards.forEach(card => {
                    const descriptor = card.descriptor || {};
                    const descriptorText = Object.entries(descriptor)
                        .map(([key, value]) => key + ': ' + Number(value).toFixed(3))
                        .join(', ');
                    const embedding = (card.embedding_preview || [])
                        .map(value => Number(value).toFixed(3))
                        .join(', ');
                    html += '<li><strong>' + card.name + '</strong> (#' + card.card_id + ')'
                        + '<br/>Descriptors: ' + descriptorText + '<br/>Embedding[0:8]: [' + embedding + ']</li>';
                });
                html += '</ul></details>';
            };
            renderZone('Hand', player.hand);
            renderZone('Battlefield', player.battlefield);
            html += '</div>';
        });
    }
    if (data.finished && data.trajectory_download) {
        html += '<p><a href="' + data.trajectory_download + '" download>Download trajectory (.jsonl)</a></p>';
    }
  stateDiv.innerHTML = html;
}
</script>
</body>
</html>"""


def _close_session() -> None:
    global _SESSION
    if _SESSION is not None:
        _SESSION.env.close()
        _SESSION = None


def _load_policy(
    policy_path: pathlib.Path,
    obs_dim: int,
    action_dim: int,
) -> Tuple[torch.nn.Module, str]:
    if not policy_path.exists():
        raise HTTPException(status_code=404, detail=f"Policy not found: {policy_path}")
    checkpoint = torch.load(policy_path, map_location=DEVICE)
    if isinstance(checkpoint, dict) and "policy_state" in checkpoint:
        policy_state = checkpoint["policy_state"]
    else:
        policy_state = checkpoint
    vocab_state = checkpoint.get("card_vocab_state") if isinstance(checkpoint, dict) else None
    cfg = checkpoint.get("config", {}) if isinstance(checkpoint, dict) else {}
    is_encoder_policy = vocab_state is not None
    if is_encoder_policy:
        card_dim = int(cfg.get("card_embedding_dim", 32))
        zone_dim = int(cfg.get("zone_embedding_dim", 64))
        use_zone_cache = bool(cfg.get("use_zone_cache", False))
        transformer_layers = int(cfg.get("transformer_layers", 0))
        transformer_heads = int(cfg.get("transformer_heads", 4))
        encoder = _build_e2e_encoder(
            card_dim,
            zone_dim,
            use_zone_cache,
            transformer_layers=transformer_layers,
            transformer_heads=transformer_heads,
        )
        weight = policy_state.get("action_encoder.0.weight")
        if weight is None:
            raise HTTPException(status_code=400, detail="Checkpoint missing action encoder weights.")
        policy_action_dim = weight.shape[1]
        use_card_embeddings = policy_action_dim > ACTION_FEATURE_DIM
        policy_model: torch.nn.Module = RecurrentPPOEncoderPolicy(
            encoder,
            policy_action_dim,
            use_card_action_embeddings=use_card_embeddings,
        ).to(DEVICE)
        policy_model.load_state_dict(policy_state)
        if vocab_state is not None and hasattr(policy_model.encoder, "vocab"):
            policy_model.encoder.vocab.load_state_dict(vocab_state)
        policy_model.eval()
        return policy_model, "encoder"
    policy_model = RecurrentPPOPolicy(obs_dim, action_dim).to(DEVICE)
    policy_model.load_state_dict(policy_state)
    policy_model.eval()
    return policy_model, "classic"


def _initial_hidden_states(policies: Dict[int, torch.nn.Module], env: SelfPlayEnv) -> Dict[int, Tuple[torch.Tensor, torch.Tensor]]:
    hidden: Dict[int, Tuple[torch.Tensor, torch.Tensor]] = {}
    for player in env.game.players:
        policy = policies[player.player_id]
        hidden[player.player_id] = policy.initial_state(device=DEVICE)
    return hidden


def _evaluate_current_state(session: SessionState) -> PendingEvaluation:
    env = session.env
    observation = session.observation
    info = session.info
    legal_actions = list(info.get("legal_actions", []))
    if not legal_actions:
        raise HTTPException(status_code=400, detail="No legal actions available.")
    acting_player = env.game.priority_player.player_id
    policy = session.policies[acting_player]
    hidden = session.hidden_states.setdefault(
        acting_player, policy.initial_state(device=DEVICE)
    )
    policy_type = session.policy_types.get(acting_player, "classic")
    if policy_type == "encoder":
        obs_tensor = policy.encode_observation(observation, env.game).to(DEVICE)
        action_feats = policy.encode_actions(legal_actions, env.game, acting_player).to(DEVICE)
    else:
        if session.encoder is None:
            raise HTTPException(status_code=500, detail="Observation encoder is not initialized.")
        _set_active_encoder(session.encoder)
        obs_tensor = extract_features(observation, env.game).to(DEVICE)
        action_feats = torch.stack(
            [encode_action(action, env.game, acting_player) for action in legal_actions]
        ).to(DEVICE)
    with torch.no_grad():
        logits, value, _, next_state = policy.forward(obs_tensor, hidden, action_feats)
        probs = torch.softmax(logits, dim=0)
    session.hidden_states[acting_player] = (next_state[0].detach(), next_state[1].detach())
    return PendingEvaluation(
        actions=legal_actions,
        logits=logits.detach().cpu(),
        probs=probs.detach().cpu(),
        value=value.detach().cpu(),
        acting_player=acting_player,
    )


def _encoder_for_player(session: SessionState, player_id: int):
    policy_kind = session.policy_types.get(player_id, "classic")
    if policy_kind == "encoder":
        policy = session.policies[player_id]
        return getattr(policy, "encoder", None)
    return session.encoder


def _card_debug_list(encoder, cards) -> List[Dict[str, object]]:
    if encoder is None or not hasattr(encoder, "card_encoder"):
        return []
    card_encoder = encoder.card_encoder
    entries: List[Dict[str, object]] = []
    for card in cards:
        descriptor_vals = card_encoder.descriptor_values(card)
        descriptor = {
            label: float(value)
            for label, value in zip(_CARD_DESCRIPTOR_LABELS, descriptor_vals)
        }
        with torch.no_grad():
            embedding = card_encoder.encode_card(card).detach().cpu().tolist()
        entries.append(
            {
                "card_id": card.card_id,
                "name": card.name,
                "descriptor": descriptor,
                "embedding_preview": embedding[:8],
            }
        )
    return entries


def _encoder_debug_snapshot(session: SessionState) -> Optional[List[Dict[str, object]]]:
    if not session.show_encoder_debug:
        return None
    snapshots: List[Dict[str, object]] = []
    for player in session.env.game.players:
        encoder = _encoder_for_player(session, player.player_id)
        if encoder is None:
            continue
        snapshots.append(
            {
                "player_id": player.player_id,
                "name": player.name,
                "hand": _card_debug_list(encoder, player.zone(ZoneType.HAND)),
                "battlefield": _card_debug_list(encoder, player.zone(ZoneType.BATTLEFIELD)),
            }
        )
    return snapshots or None


def _format_card(card) -> str:
    details = f"{card.name} (#{card.card_id})"
    if card.tapped:
        details += " [tapped]"
    if card.power is not None and card.toughness is not None:
        details += f" {card.power}/{card.toughness}"
    return details


def _cards_in_zone(player, zone_type: ZoneType) -> List[str]:
    zone = player.zone(zone_type)
    return [_format_card(card) for card in zone]


def _player_snapshot(env: SelfPlayEnv, labels: Dict[int, str]) -> Sequence[Dict[str, object]]:
    snapshot = []
    for player in env.game.players:
        snapshot.append(
            {
                "player_id": player.player_id,
                "name": player.name,
                "life": player.life,
                "hand_size": len(player.zone(ZoneType.HAND)),
                "battlefield_size": len(player.zone(ZoneType.BATTLEFIELD)),
                "policy": labels.get(player.player_id, ""),
                "hand": _cards_in_zone(player, ZoneType.HAND),
                "battlefield": _cards_in_zone(player, ZoneType.BATTLEFIELD),
                "graveyard": _cards_in_zone(player, ZoneType.GRAVEYARD),
            }
        )
    return snapshot


def _state_payload(
    session: SessionState,
    pending: PendingEvaluation,
    last_action: Optional[Dict[str, object]],
    auto_actions: Sequence[Dict[str, object]] | None,
) -> Dict[str, object]:
    env = session.env
    phase = env.game.phase_handler.current_phase
    if isinstance(phase, PhaseType):
        phase_name = phase.name
    else:
        phase_name = str(phase)
    actions_payload = []
    for idx, action in enumerate(pending.actions):
        actions_payload.append(
            {
                "index": idx,
                "action": action,
                "logit": float(pending.logits[idx].item()),
                "probability": float(pending.probs[idx].item()),
            }
        )
    return {
        "step": session.step_index,
        "turn": env.game.phase_handler.turn_number,
        "phase": phase_name,
        "priority_player": {
            "id": pending.acting_player,
            "name": env.game.priority_player.name,
            "policy": session.policy_labels.get(pending.acting_player, ""),
        },
        "value": float(pending.value.item()),
        "actions": actions_payload,
        "players": _player_snapshot(env, session.policy_labels),
        "last_action": last_action,
        "auto_actions": list(auto_actions or []),
        "human_player": session.human_player,
        "awaiting_human": session.awaiting_human,
        "trajectory_size": len(session.trajectory),
        "finished": False,
        "encoder_debug": _encoder_debug_snapshot(session),
    }


def _record_trajectory(
    session: SessionState,
    pending: PendingEvaluation,
    action_index: int,
    action: str,
    probability: float,
    logit: float,
    reward: float,
    observation_before: dict,
    observation_after: dict,
    legal_actions: Sequence[str],
    is_human: bool,
) -> None:
    session.trajectory.append(
        {
            "step": session.step_index,
            "actor": pending.acting_player,
            "action": action,
            "probability": probability,
            "logit": logit,
            "reward": reward,
            "legal_actions": list(legal_actions),
            "observation": copy.deepcopy(observation_before),
            "next_observation": copy.deepcopy(observation_after),
            "is_human": is_human,
        }
    )


def _apply_action_from_pending(
    session: SessionState,
    pending: PendingEvaluation,
    action_index: int,
    is_human: bool,
) -> Tuple[bool, bool, Dict[str, object]]:
    legal_actions = list(pending.actions)
    action = legal_actions[action_index]
    probability = float(pending.probs[action_index].item())
    logit = float(pending.logits[action_index].item())
    observation_before = session.observation
    observation_after, reward, terminated, truncated, info = session.env.step(action)
    session.observation = observation_after
    session.info = info
    session.step_index += 1
    session.pending = None
    session.awaiting_human = False
    _record_trajectory(
        session,
        pending,
        action_index,
        action,
        probability,
        logit,
        float(reward),
        observation_before,
        observation_after,
        legal_actions,
        is_human,
    )
    last_action = {
        "action": action,
        "probability": probability,
        "logit": logit,
        "reward": float(reward),
        "actor": pending.acting_player,
        "is_human": is_human,
    }
    return terminated, truncated, last_action


def _should_pause(session: SessionState, pending: PendingEvaluation) -> bool:
    if len(pending.actions) <= 1:
        return False
    if session.human_player is None:
        return True
    return pending.acting_player == session.human_player


def _finished_payload(
    session: SessionState,
    last_action: Optional[Dict[str, object]],
    auto_actions: Sequence[Dict[str, object]] | None,
) -> Dict[str, object]:
    env = session.env
    phase = env.game.phase_handler.current_phase
    if isinstance(phase, PhaseType):
        phase_name = phase.name
    else:
        phase_name = str(phase)
    players_snapshot = _player_snapshot(env, session.policy_labels)
    winner_id = env.game.winner
    winner_label = None
    if winner_id is not None:
        winner_player = env.game.player(winner_id)
        winner_label = f"{winner_player.name} (P{winner_player.player_id})"
    turn_number = env.game.phase_handler.turn_number
    global _LAST_TRAJECTORY
    steps_copy = copy.deepcopy(session.trajectory)
    trajectory_size = len(steps_copy)
    encoder_debug = _encoder_debug_snapshot(session)
    _LAST_TRAJECTORY = {
        "seed": session.seed,
        "steps": steps_copy,
        "human_player": session.human_player,
        "policy_labels": copy.deepcopy(session.policy_labels),
        "episode_length": trajectory_size,
    }
    _close_session()
    return {
        "step": session.step_index,
        "turn": turn_number,
        "phase": phase_name,
        "value": 0.0,
        "actions": [],
        "players": players_snapshot,
        "last_action": last_action,
        "auto_actions": list(auto_actions or []),
        "finished": True,
        "winner": winner_label,
        "trajectory": steps_copy,
        "human_player": session.human_player,
        "awaiting_human": False,
        "trajectory_size": trajectory_size,
        "trajectory_download": "/trajectory",
        "seed": session.seed,
        "encoder_debug": encoder_debug,
    }


def _advance_until_pause(
    session: SessionState,
    last_action: Optional[Dict[str, object]],
) -> Dict[str, object]:
    auto_actions: List[Dict[str, object]] = []
    while True:
        try:
            pending = _evaluate_current_state(session)
        except HTTPException as exc:
            if getattr(exc, "detail", "") == "No legal actions available.":
                session.pending = None
                return _finished_payload(session, last_action, auto_actions)
            raise
        session.pending = pending
        if _should_pause(session, pending):
            session.awaiting_human = (
                session.human_player is not None
                and pending.acting_player == session.human_player
                and len(pending.actions) > 1
            )
            return _state_payload(session, pending, last_action, auto_actions)
        session.awaiting_human = False
        action_index = int(torch.argmax(pending.probs).item())
        terminated, truncated, action_info = _apply_action_from_pending(
            session,
            pending,
            action_index,
            is_human=False,
        )
        auto_actions.append(
            {
                "action": action_info["action"],
                "probability": action_info["probability"],
                "logit": action_info["logit"],
                "reward": action_info["reward"],
                "actor": action_info.get("actor"),
            }
        )
        last_action = action_info
        if terminated or truncated:
            return _finished_payload(session, last_action, auto_actions)
    session.awaiting_human = False
    return _state_payload(session, session.pending, last_action, auto_actions)


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse(content=_html_page())


@app.get("/trajectory")
async def download_trajectory() -> Response:
    global _LAST_TRAJECTORY
    if not _LAST_TRAJECTORY:
        raise HTTPException(status_code=404, detail="No trajectory available. Play through an episode first.")
    payload = json.dumps(_LAST_TRAJECTORY, separators=(",", ":"))
    headers = {"Content-Disposition": "attachment; filename=trajectory.json"}
    return Response(content=payload, media_type="application/json", headers=headers)


@app.post("/start")
async def start_session(request: StartRequest) -> Dict[str, object]:
    global _SESSION
    global _LAST_TRAJECTORY
    _close_session()
    _LAST_TRAJECTORY = None
    policy_path = pathlib.Path(request.policy_path).expanduser().resolve()
    opponent_path = (
        pathlib.Path(request.opponent_policy_path).expanduser().resolve()
        if request.opponent_policy_path
        else None
    )
    env = SelfPlayEnv(seed=request.seed)
    encoder = _build_fixed_encoder(request.cache_zone_embeddings)
    _set_active_encoder(encoder)
    observation, info = env.reset(seed=request.seed)
    if hasattr(encoder, "clear_cache"):
        encoder.clear_cache()
    obs_dim = extract_features(observation, env.game).numel()
    action_dim = encode_action(
        info["legal_actions"][0],
        env.game,
        env.game.priority_player.player_id,
    ).numel()
    policy_map: Dict[int, torch.nn.Module] = {}
    policy_types: Dict[int, str] = {}
    policy_labels: Dict[int, str] = {}
    players = list(env.game.players)
    valid_players = {player.player_id for player in players}
    if request.human_player is not None and request.human_player not in valid_players:
        raise HTTPException(status_code=400, detail="human_player must be a valid player id (1 or 2)")
    for idx, player in enumerate(players):
        path_for_player = policy_path if idx == 0 or opponent_path is None else opponent_path
        policy_model, policy_kind = _load_policy(path_for_player, obs_dim, action_dim)
        policy_map[player.player_id] = policy_model
        policy_types[player.player_id] = policy_kind
        label_base = path_for_player.name
        policy_labels[player.player_id] = f"{label_base} (P{player.player_id})"
    session = SessionState(
        env=env,
        policies=policy_map,
        observation=observation,
        info=info,
        hidden_states=_initial_hidden_states(policy_map, env),
        deterministic=request.deterministic,
        step_index=0,
        encoder=encoder,
        policy_types=policy_types,
        policy_labels=policy_labels,
        show_encoder_debug=request.include_encoder_debug,
        human_player=request.human_player,
        seed=request.seed,
    )
    session.pending = _evaluate_current_state(session)
    session.awaiting_human = False
    _SESSION = session
    if request.human_player is not None and request.human_player not in {player.player_id for player in env.game.players}:
        raise HTTPException(status_code=400, detail="human_player must be 1 or 2 for the current setup")
    if session.human_player is not None:
        return _advance_until_pause(session, last_action=None)
    return _state_payload(session, session.pending, None, [])


@app.post("/step")
async def step_session(request: StepRequest) -> Dict[str, object]:
    global _SESSION
    if _SESSION is None or _SESSION.pending is None:
        raise HTTPException(status_code=400, detail="No active session. Start the visualizer first.")
    session = _SESSION
    pending = session.pending
    actions = list(pending.actions)
    if not actions:
        raise HTTPException(status_code=400, detail="No legal actions available.")
    probs_tensor = pending.probs
    if request.action is not None:
        if request.action not in actions:
            raise HTTPException(status_code=400, detail="Selected action is not legal in this position.")
        action_index = actions.index(request.action)
    else:
        mode = request.mode
        if mode == "greedy":
            action_index = int(torch.argmax(probs_tensor).item())
        elif mode == "sample":
            distribution = torch.distributions.Categorical(probs_tensor)
            action_index = int(distribution.sample().item())
        else:
            if session.deterministic:
                action_index = int(torch.argmax(probs_tensor).item())
            else:
                distribution = torch.distributions.Categorical(probs_tensor)
                action_index = int(distribution.sample().item())
    is_human = session.human_player is not None and pending.acting_player == session.human_player
    terminated, truncated, last_action = _apply_action_from_pending(
        session,
        pending,
        action_index,
        is_human=is_human,
    )
    if terminated or truncated:
        return _finished_payload(session, last_action, auto_actions=[])
    return _advance_until_pause(session, last_action)