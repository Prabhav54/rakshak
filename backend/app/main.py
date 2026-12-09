"""RAKSHAK API.

Read-only endpoints serve the precomputed day (alerts, logs, entities, frames, summaries, eval).
Live endpoints (agent questions, rule compiler) call Gemini and are rate-limited per IP, capped per
day, and cached, so the public demo cannot burn the free quota.
"""
import json
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.app import views
from backend.index import query as index

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
RATE_PER_HOUR = int(os.getenv("RATE_LIMIT_PER_HOUR", "20"))
DAILY_CAP = int(os.getenv("LIVE_DAILY_CALL_CAP", "200"))
ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGIN", "http://localhost:3000").split(",") if o.strip()]

app = FastAPI(title="RAKSHAK API")

# Load the embedding model in the background at start-up, so the first meaning search after a cold
# start answers in seconds instead of timing out. Health checks don't wait for it.
threading.Thread(target=index._embedder, daemon=True).start()
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_origin_regex=r"https://.*\.vercel\.app",
                   allow_methods=["GET", "POST"], allow_headers=["*"])
if (PROCESSED / "media").exists():
    app.mount("/media", StaticFiles(directory=PROCESSED / "media"), name="media")

hits: dict[str, deque] = defaultdict(deque)
budget = {"day": time.strftime("%Y-%m-%d"), "used": 0}
STARTED = time.time()


def processed(scenario: str, name: str):
    path = PROCESSED / scenario / f"{name}.json"
    if not path.exists():
        raise HTTPException(404, f"no {name} for {scenario}")
    return json.loads(path.read_text())


def guard_live(request: Request):
    """Per-IP hourly limit + global daily budget for anything that may call Gemini."""
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    now = time.time()
    q = hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE_PER_HOUR:
        raise HTTPException(429, "You've asked a lot this hour. Try one of the suggested questions, they're cached.")
    today = time.strftime("%Y-%m-%d")
    if budget["day"] != today:
        budget.update(day=today, used=0)
    if budget["used"] >= DAILY_CAP:
        raise HTTPException(429, "Today's live AI budget for this demo is used up. Cached answers still work.")
    q.append(now)


def spend():
    budget["used"] += 1


@app.get("/api/health")
def health():
    from backend.llm.gemini import CHAINS
    return {"ok": True, "uptime_s": int(time.time() - STARTED), "index": index.DB_PATH.exists(),
            "models": CHAINS, "live_calls_today": budget["used"], "daily_cap": DAILY_CAP}


@app.get("/api/scenarios")
def scenarios():
    return views.scenarios()


@app.get("/api/{scenario}/alerts")
def alerts(scenario: str):
    return processed(scenario, "alerts")


@app.get("/api/{scenario}/logs")
def logs(scenario: str):
    return processed(scenario, "logs")


@app.get("/api/{scenario}/entities")
def entities(scenario: str):
    return processed(scenario, "entities")


@app.get("/api/{scenario}/entities/{entity_id}")
def entity(scenario: str, entity_id: str):
    ent = next((e for e in processed(scenario, "entities") if e["entity_id"] == entity_id), None)
    if not ent:
        raise HTTPException(404, "unknown entity")
    frames = index.search(scenario, entity=entity_id, limit=500)
    return {"entity": ent, "episodes": index.episodes(frames)}


@app.get("/api/{scenario}/events")
def events(scenario: str):
    return processed(scenario, "events")


@app.get("/api/{scenario}/summaries")
def summaries(scenario: str):
    return processed(scenario, "summaries")


@app.get("/api/{scenario}/extras")
def extras(scenario: str):
    return {k: processed(scenario, k) for k in ("actions", "decisions", "reasoner_trace", "meta")}


@app.get("/api/{scenario}/frames")
def frames(scenario: str, start: str | None = None, end: str | None = None, zone: str | None = None,
           limit: int = 300):
    return index.search(scenario, start=start, end=end, zone=zone, limit=min(limit, 2000))


@app.get("/api/{scenario}/timeline")
def timeline(scenario: str):
    processed(scenario, "frames")  # 404 if unknown
    return views.timeline(scenario)


@app.get("/api/{scenario}/query")
def query(scenario: str, q: str):
    return index.ask_index(scenario, q)


@app.get("/api/{scenario}/semantic")
def semantic(scenario: str, q: str, k: int = 12):
    return index.semantic_search(scenario, q, k=min(k, 50))


class AskBody(BaseModel):
    scenario: str = "day1"
    question: str
    history: list[dict] = []


@app.post("/api/ask")
def ask(body: AskBody, request: Request):
    from backend.agent.agent import answer, cached_answer
    hit = cached_answer(body.scenario, body.question) if not body.history else None
    if hit:
        return hit | {"cached": True}
    guard_live(request)
    spend()
    return answer(body.scenario, body.question, body.history)


class CompileBody(BaseModel):
    text: str


@app.get("/api/rules")
def rules():
    return yaml.safe_load((ROOT / "data" / "rules.yaml").read_text())


@app.post("/api/rules/compile")
def compile_rule(body: CompileBody, request: Request):
    from backend.agent.rule_compiler import compile_rule as compile_fn, cached_compile
    hit = cached_compile(body.text)
    if hit:
        return hit
    guard_live(request)
    spend()
    return compile_fn(body.text)


class BacktestBody(BaseModel):
    rule: dict
    scenarios: list[str] = ["day1", "day2"]


@app.post("/api/rules/backtest")
def backtest(body: BacktestBody):
    from backend.agent.rule_compiler import backtest as backtest_fn
    return backtest_fn(body.rule, body.scenarios)


@app.get("/api/eval")
def eval_report():
    path = PROCESSED / "eval_report.json"
    if not path.exists():
        raise HTTPException(404, "eval not run yet")
    return json.loads(path.read_text())


@app.get("/api/video")
def video():
    if not (PROCESSED / "video_oakpark" / "meta.json").exists():
        raise HTTPException(404, "no video processed")
    return views.video("video_oakpark")
