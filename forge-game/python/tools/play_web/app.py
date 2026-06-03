"""Web UI to play the mono-red mirror against a trained forge2p policy.

A small FastAPI app: you play one seat in the browser, the trained policy plays
the other. Forced single-option windows (the ~85% "pass priority" steps) and the
AI's whole turn are auto-resolved server-side, so the page only ever asks you to
choose at a real decision point.

Run (from the forge-game/ directory, where the checkpoints live)::

    cd forge-game
    PYTHONPATH=python:python/src .venv/bin/python -m tools.play_web.app \
        --checkpoint policy_stabilized_B_ep650.pt --port 8000

then open http://127.0.0.1:8000 in a browser.
"""

from __future__ import annotations

import argparse
import random
from typing import Any, Dict, List, Optional

import numpy as np
import torch
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from forge2p.rl.rl_self_play import DEVICE, SelfPlayEnv
from forge2p.rl.training.rl_self_play_ppo_lstm_encoder import (
    PPOSelfPlayEncoderConfig,
    _policy_from_checkpoint,
)
from forge2p.rl.inference.play_vs_policy import card_label, describe
from forge2p.sequential_env import InteractionState
from forge2p.zone import ZoneType

app = FastAPI(title="forge2p — Play vs Policy")

DEFAULT_CHECKPOINT = "policy_stabilized_B_ep650.pt"
DEFAULT_SCENARIO: Optional[str] = None
_POLICY_CACHE: Dict[str, Any] = {}


def _policy(path: str):
    if path not in _POLICY_CACHE:
        _POLICY_CACHE[path] = _policy_from_checkpoint(PPOSelfPlayEncoderConfig(), path)
    return _POLICY_CACHE[path]


class Session:
    def __init__(self, checkpoint: str, seed: int, human_second: bool,
                 scenario: Optional[str] = None) -> None:
        self.checkpoint = checkpoint
        self.seed = seed
        self.scenario = scenario
        self.policy = _policy(checkpoint)
        random.seed(seed)
        torch.manual_seed(seed)
        env_kwargs: Dict[str, Any] = dict(seed=seed, alternate_starting_player=False)
        if scenario:
            env_kwargs["scenario"] = scenario
        self.env = SelfPlayEnv(**env_kwargs)
        self.obs, self.info = self.env.reset(seed=seed)
        self.human_id = self.env.game.players[1].player_id if human_second else self.env.game.players[0].player_id
        self.ai_state = self.policy.initial_state(device=DEVICE)
        self.log: List[str] = []
        self.steps = 0

    def _legal(self) -> List[int]:
        return list(np.nonzero(np.asarray(self.info["action_mask"], dtype=bool))[0])

    def advance(self) -> None:
        """Run AI turns + forced single-option human steps until a real human decision."""
        self.log = []
        while self.env.game.winner is None and self.steps < 8000:
            legal = self._legal()
            if not legal:
                break
            acting = self.env.game.priority_player.player_id
            if acting == self.human_id:
                if len(legal) > 1:
                    return  # a real choice for the human — stop here
                action = legal[0]  # forced — auto-resolve silently
            else:
                with torch.no_grad():
                    # Sample from the policy rather than argmax: these policies are trained
                    # with stochastic rollouts, so their greedy argmax can be degenerate
                    # (e.g. never selecting "play land" -> the AI durdles, mana-screwed by
                    # its own inaction). Sampling reproduces the behavior it actually learned.
                    action, _, _, _, self.ai_state, _ = self.policy.act(
                        self.obs, self.info["action_mask"], self.env.game, self.ai_state,
                        acting, epsilon=0.0, deterministic=False,
                    )
                action = int(action)
                if len(legal) > 1:
                    self.log.append(describe(self.env, action))
            self.obs, _, terminated, truncated, self.info = self.env.step(action)
            self.steps += 1

    def apply(self, action: int) -> bool:
        if action not in self._legal():
            return False
        self.obs, _, _, _, self.info = self.env.step(action)
        self.steps += 1
        self.advance()
        return True

    def state(self) -> Dict[str, Any]:
        g = self.env.game
        me = g.player(self.human_id)
        opp = g.opponents(self.human_id)[0]
        winner = g.winner
        over = winner is not None or self.steps >= 8000

        def board(p):
            return [card_label(c) for c in sorted(p.zone(ZoneType.BATTLEFIELD), key=lambda c: c.card_id)]

        legal = self._legal() if not over else []
        your_turn = (not over) and g.priority_player.player_id == self.human_id
        st = self.env._interaction_state
        if over:
            prompt = ""
        elif st == InteractionState.SELECT_TARGET:
            prompt = "Choose a target"
        elif st != InteractionState.NEUTRAL:
            prompt = st.name.replace("_", " ").title()
        else:
            prompt = f"{g.phase_handler.current_phase.name.replace('_', ' ').title()} — your move"

        return {
            "you_life": me.life,
            "ai_life": opp.life,
            "you_hand": [card_label(c) for c in me.zone(ZoneType.HAND)],
            "you_board": board(me),
            "ai_board": board(opp),
            "phase": g.phase_handler.current_phase.name.replace("_", " ").title(),
            "active": "You" if g.active_player.player_id == self.human_id else "AI",
            "your_turn": your_turn,
            "prompt": prompt,
            "legal": [{"index": int(a), "label": describe(self.env, a)} for a in legal],
            "ai_log": list(self.log),
            "over": over,
            "winner": ("you" if winner == self.human_id else "ai") if winner is not None else None,
            "seed": self.seed,
            "checkpoint": self.checkpoint,
        }


_SESSION: Optional[Session] = None


def _new_session(checkpoint: Optional[str], seed: Optional[int], human_second: bool) -> Session:
    global _SESSION
    s = Session(checkpoint or DEFAULT_CHECKPOINT, seed if seed is not None else random.randint(0, 2**31 - 1), human_second, scenario=DEFAULT_SCENARIO)
    s.advance()
    _SESSION = s
    return s


class NewReq(BaseModel):
    seed: Optional[int] = None
    human_second: bool = False
    checkpoint: Optional[str] = None


class ActionReq(BaseModel):
    index: int


@app.post("/new")
def new_game(req: NewReq) -> JSONResponse:
    return JSONResponse(_new_session(req.checkpoint, req.seed, req.human_second).state())


@app.get("/state")
def get_state() -> JSONResponse:
    if _SESSION is None:
        return JSONResponse(_new_session(None, None, False).state())
    return JSONResponse(_SESSION.state())


@app.post("/action")
def do_action(req: ActionReq) -> JSONResponse:
    if _SESSION is None:
        _new_session(None, None, False)
    _SESSION.apply(req.index)
    return JSONResponse(_SESSION.state())


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


PAGE = """<!doctype html><html><head><meta charset=utf-8><title>forge2p — Play vs Policy</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
 :root{--bg:#0e1411;--panel:#16201b;--line:#2b3a31;--txt:#e8efe9;--dim:#8aa395;--gold:#e3c36a;--red:#c8553d;--blue:#4a7a9b}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.4 ui-sans-serif,system-ui,Segoe UI,Roboto}
 .wrap{max-width:860px;margin:0 auto;padding:16px}
 h1{font-size:16px;margin:0;letter-spacing:.5px;color:var(--gold)}
 .top{display:flex;align-items:center;gap:12px;margin-bottom:10px}
 .top .sp{flex:1}
 button{background:#23332b;color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:8px 12px;cursor:pointer;font:inherit}
 button:hover{background:#2e4438;border-color:#4a6353}
 .panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0}
 .life{font-size:22px;font-weight:700}
 .who{color:var(--dim);font-size:12px;text-transform:uppercase;letter-spacing:1px}
 .row{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;min-height:30px}
 .chip{padding:5px 9px;border-radius:7px;border:1px solid var(--line);background:#1b2922;font-size:13px}
 .chip.land{border-color:#5a4a2a;color:#d8c79a}
 .chip.tap{opacity:.45}
 .chip.crea{border-color:#3a5547}
 .empty{color:var(--dim);font-style:italic}
 .mid{display:flex;align-items:center;gap:10px;color:var(--dim);font-size:13px;margin:4px 0}
 .prompt{color:var(--gold);font-weight:600}
 .acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
 .acts button{background:#274b3a;border-color:#3f7a5c}
 .acts button:hover{background:#316b4f}
 .log{color:var(--dim);font-size:13px;max-height:120px;overflow:auto;white-space:pre-wrap}
 .banner{text-align:center;font-size:26px;font-weight:800;padding:18px;border-radius:12px;margin:10px 0}
 .win{background:#1f3a2a;color:#7fe0a0;border:1px solid #3f7a5c}
 .lose{background:#3a1f1f;color:#e08a7f;border:1px solid #7a4a3f}
 .hand .chip{background:#22312a;cursor:default}
</style></head><body><div class=wrap>
 <div class=top><h1>forge2p — Play vs Policy</h1><div class=sp></div>
   <label class=who><input type=checkbox id=second> AI first</label>
   <button onclick=newGame()>New game</button></div>
 <div id=banner></div>
 <div class=panel><div class=who>AI opponent</div><div class=life id=ailife></div>
   <div class=row id=aiboard></div></div>
 <div class=mid><span id=phase></span> · <span class=prompt id=prompt></span></div>
 <div class=acts id=acts></div>
 <div class=panel><div class=who>You</div><div class=life id=youlife></div>
   <div class=row id=youboard></div>
   <div class=who style=margin-top:10px>Your hand</div><div class="row hand" id=hand></div></div>
 <div class=panel><div class=who>AI moves last turn</div><div class=log id=log></div>
   <div class=who style=margin-top:8px id=meta></div></div>
</div>
<script>
function chip(lbl){const d=document.createElement('span');d.className='chip';
  const l=lbl.toLowerCase();
  if(l.includes('mountain')||l.includes('land'))d.className+=' land';
  else if(l.includes('/'))d.className+=' crea';
  if(l.includes('tapped'))d.className+=' tap';
  d.textContent=lbl;return d;}
function fill(id,arr){const e=document.getElementById(id);e.innerHTML='';
  if(!arr.length){const s=document.createElement('span');s.className='empty';s.textContent='(empty)';e.appendChild(s);return;}
  arr.forEach(x=>e.appendChild(chip(x)));}
function render(s){
  document.getElementById('ailife').textContent=s.ai_life+' ❤';
  document.getElementById('youlife').textContent=s.you_life+' ❤';
  fill('aiboard',s.ai_board);fill('youboard',s.you_board);fill('hand',s.you_hand);
  document.getElementById('phase').textContent=(s.active==='You'?'Your turn':"AI's turn")+' · '+s.phase;
  document.getElementById('prompt').textContent=s.over?'':s.prompt;
  document.getElementById('log').textContent=s.ai_log.length?('• '+s.ai_log.join('\\n• ')):'—';
  document.getElementById('meta').textContent='checkpoint: '+s.checkpoint+'  ·  seed: '+s.seed;
  const acts=document.getElementById('acts');acts.innerHTML='';
  if(!s.over&&s.your_turn){s.legal.forEach(a=>{const b=document.createElement('button');
    b.textContent=a.label;b.onclick=()=>act(a.index);acts.appendChild(b);});}
  const ban=document.getElementById('banner');
  ban.innerHTML='';if(s.over){const d=document.createElement('div');
    d.className='banner '+(s.winner==='you'?'win':'lose');
    d.textContent=s.winner==='you'?'🏆 You win!':(s.winner==='ai'?'💀 The AI wins':'Draw');ban.appendChild(d);}
}
async function post(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});return r.json();}
async function act(i){render(await post('/action',{index:i}));}
async function newGame(){render(await post('/new',{human_second:document.getElementById('second').checked}));}
async function init(){const r=await fetch('/state');render(await r.json());}
init();
</script></body></html>"""


def main() -> None:
    import uvicorn

    global DEFAULT_CHECKPOINT, DEFAULT_SCENARIO
    p = argparse.ArgumentParser(description="Web UI to play against a forge2p policy.")
    p.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT, help="Policy checkpoint to face.")
    p.add_argument("--scenario", default=None, help="SelfPlayEnv scenario (e.g. race_read_mf). Default: mono-red mirror.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()
    DEFAULT_CHECKPOINT = args.checkpoint
    DEFAULT_SCENARIO = args.scenario
    print(f"Serving forge2p play-vs-policy at http://{args.host}:{args.port}  "
          f"(checkpoint: {args.checkpoint}, scenario: {args.scenario or 'mono-red mirror'})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
