"""RAKSHAK API.

Read-only endpoints serve the precomputed day (alerts, logs, entities, frames, summaries, eval).
Live endpoints (agent questions, rule compiler) call Gemini and are rate-limited per IP, capped per
day, and cached, so the public demo cannot burn the free quota.
"""
import json
import os
import re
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

app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_origin_regex=r"https://rakshak[-a-z0-9]*\.vercel\.app",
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
    from backend.agent.agent import answer, cached_answer, guarded
    hit = cached_answer(body.scenario, body.question) if not body.history else None
    if hit:
        return guarded(body.scenario, body.question, hit | {"cached": True})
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
    scenarios: list[str] = ["day1", "day2", "day3"]


@app.post("/api/rules/backtest")
def backtest(body: BacktestBody):
    from backend.agent.rule_compiler import backtest as backtest_fn
    return backtest_fn(body.rule, body.scenarios)


class InjectFrame(BaseModel):
    description: str
    zone: str


class InjectBody(BaseModel):
    scenario: str = "day1"
    time: str = "23:30"
    frames: list[InjectFrame]


@app.post("/api/inject")
def inject_frames(body: InjectBody, request: Request):
    """Replays the stored day up to `time`, then runs the typed frames on top (see backend/agent/inject.py)."""
    from backend.agent.inject import inject
    if not 1 <= len(body.frames) <= 6 or any(len(f.description) > 240 for f in body.frames):
        raise HTTPException(400, "Send 1 to 6 frames, each under 240 characters.")
    if body.scenario not in ("day1", "day2", "day3") or not (PROCESSED / body.scenario / "observations.json").exists():
        raise HTTPException(404, "unknown day")
    guard_live(request)
    spend()
    return inject(body.scenario, body.time, [f.model_dump() for f in body.frames])


class ImageBody(BaseModel):
    image_b64: str
    name: str = "upload"


@app.post("/api/analyse-image")
def analyse_image(body: ImageBody, request: Request):
    """One still image through the vision prompt: caption, zone and objects, the same schema as video frames."""
    import base64
    from backend.core.schemas import VideoBatch
    from backend.llm.gemini import LLMUnavailable, get_llm
    raw = base64.b64decode(body.image_b64.split(",")[-1])
    if len(raw) > 2_000_000:
        raise HTTPException(413, "Images up to 2 MB, please.")
    guard_live(request)
    spend()
    prompt = (ROOT / "prompts" / "vlm_frame_v2.md").read_text().replace("{ids}", "img-1")
    try:
        batch, model, meta = get_llm().complete_json("vlm_image", prompt, VideoBatch, chain="fast", images=[raw])
    except (LLMUnavailable, ValueError):
        raise HTTPException(503, "The vision model is busy right now; try a sample image, those are cached.")
    frame = batch.frames[0] if batch.frames else None
    return {"model": model, "cached": bool(meta.get("cached")) if isinstance(meta, dict) else False,
            "caption": frame.caption if frame else "", "zone": frame.zone if frame else "",
            "objects": [o.model_dump(exclude_none=True) for o in (frame.objects if frame else [])]}


class ClipFrameIn(BaseModel):
    t: float
    image_b64: str


class ClipBody(BaseModel):
    frames: list[ClipFrameIn]
    duration: float
    start_time: str = "23:30"
    place: str = ""
    prior: dict | None = None  # the `state` from the previous batch of the same clip


@app.post("/api/clip/analyse")
def clip_analyse(body: ClipBody, request: Request):
    """An uploaded video, as keyframes picked in the browser. Stateless: nothing is stored."""
    import base64
    import binascii
    from backend.llm.gemini import LLMUnavailable
    from backend.video import clip
    if not 1 <= len(body.frames) <= clip.MAX_FRAMES:
        raise HTTPException(400, f"Send 1 to {clip.MAX_FRAMES} keyframes.")
    if body.prior is not None:
        times = body.prior.get("times")
        if not isinstance(times, list) or len(times) + len(body.frames) > 40 or len(json.dumps(body.prior)) > 150_000:
            raise HTTPException(400, "The earlier part of the clip is too long; analyse a shorter clip.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", body.start_time):
        raise HTTPException(400, "start_time must be HH:MM.")
    try:
        frames = [(f.t, base64.b64decode(f.image_b64.split(",")[-1], validate=True)) for f in body.frames]
    except binascii.Error:
        raise HTTPException(400, "Keyframes must be base64 JPEG.")
    if sum(len(b) for _, b in frames) > 3_200_000:
        raise HTTPException(413, "Keyframes are too large in total.")
    guard_live(request)
    spend()
    try:
        return clip.analyse(sorted(frames), body.duration, body.start_time, body.place[:80], body.prior)
    except (LLMUnavailable, ValueError):
        raise HTTPException(503, "Every vision model is busy right now. Wait a minute and press Analyse again.")


class ClipAskBody(BaseModel):
    analysis: dict
    question: str


@app.post("/api/clip/ask")
def clip_ask(body: ClipAskBody, request: Request):
    from backend.llm.gemini import LLMUnavailable
    from backend.video import clip
    if not 1 <= len(body.question) <= 300 or len(json.dumps(body.analysis)) > 80_000:
        raise HTTPException(400, "Question or analysis is too long.")
    guard_live(request)
    spend()
    try:
        return clip.ask(body.analysis, body.question)
    except (LLMUnavailable, ValueError):
        raise HTTPException(503, "The model is busy right now. Ask again in a moment.")


@app.get("/api/eval")
def eval_report():
    path = PROCESSED / "eval_report.json"
    if not path.exists():
        raise HTTPException(404, "eval not run yet")
    return json.loads(path.read_text())


@app.get("/api/video")
def video(name: str = "video_bay"):
    if name not in views.VIDEOS or not (PROCESSED / name / "meta.json").exists():
        raise HTTPException(404, "no such video")
    return views.video(name)
