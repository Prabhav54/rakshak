"""The analyst agent: answers follow-up questions about the day by calling tools.

The loop is deliberately plain:
    ask Gemini (with tool definitions) -> if it asks for tools, run them and send results back
    -> repeat until it answers in text, or MAX_STEPS is reached.
Every step goes into a trace that the UI shows. Frame ids cited in the answer are checked against
the index; anything not in the index is removed and flagged, so the agent can't invent evidence.
"""
import json
import re
import time
from pathlib import Path

from google.genai import types

from backend.agent.tools import REQUIRED, TOOLS
from backend.index import query as index
from backend.llm.gemini import CHAINS, LLMUnavailable, get_llm

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = (ROOT / "prompts" / "agent_v3.md").read_text()
CACHE_PATH = ROOT / "data" / "processed" / "agent_cache.json"
MAX_STEPS = 6
FRAME_RE = re.compile(r"\b(?:day\d|video_\w+?)-[0-9A-Za-z:_-]*\d")  # broad on purpose: anything id-like gets checked


def declarations() -> list[types.Tool]:
    decls = []
    for name, (_fn, desc, params) in TOOLS.items():
        props = {k: {"type": "string", "description": v} for k, v in params.items()}
        decls.append(types.FunctionDeclaration(name=name, description=desc, parameters_json_schema={
            "type": "object", "properties": props, "required": REQUIRED.get(name, [])}))
    return [types.Tool(function_declarations=decls)]


def short(result: dict, limit: int = 220) -> str:
    text = json.dumps(result)
    return text if len(text) <= limit else text[:limit] + "..."


def normalise(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", q.lower()).strip()


def cached_answer(scenario: str, question: str) -> dict | None:
    if not CACHE_PATH.exists():
        return None
    return json.loads(CACHE_PATH.read_text()).get(f"{scenario}|{normalise(question)}")


def check_citations(scenario: str, text: str) -> tuple[str, list[dict], list[str]]:
    db = index.connect()
    cited, bad = [], []
    for fid in dict.fromkeys(FRAME_RE.findall(text)):
        # A day's answer may also cite the real-video clip (list_objects with source="video").
        source = fid.split("-")[0]
        allowed = source == scenario or source.startswith("video")
        row = db.execute("SELECT frame_id, sec, zone, description FROM frames WHERE frame_id = ? AND scenario = ?",
                         (fid, source)).fetchone() if allowed else None
        if row:
            cited.append({"frame_id": fid, "time": f"{row['sec'] // 3600:02d}:{row['sec'] % 3600 // 60:02d}",
                          "zone": row["zone"], "description": row["description"]})
        else:
            bad.append(fid)
            # Drop the made-up id together with its brackets; the UI says how many were removed.
            text = re.sub(rf"\s*[\[(]*{re.escape(fid)}[\])]*", "", text)
    return text, cited, bad


def answer(scenario: str, question: str, history: list[dict] | None = None) -> dict:
    """Answer with one model from start to finish. If it fails mid-way, start over on the next one:
    a conversation that already holds one model's function calls can't be continued by another."""
    t_start = time.time()
    notes = []
    for model in CHAINS["fast"]:
        try:
            out = run_loop(scenario, question, history, model)
        except LLMUnavailable:
            notes.append({"step": 0, "type": "retry", "note": f"{model} unavailable, trying the next model"})
            continue
        out["trace"] = notes + out["trace"]
        out["latency_ms"] = int((time.time() - t_start) * 1000)
        return out
    return fallback(scenario, question, "The AI model is unavailable right now (free-tier quota). "
                                        "Here is what the index returns for your question:")


def run_loop(scenario: str, question: str, history: list[dict] | None, model: str) -> dict:
    llm = get_llm()
    contents = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])]) for h in history or []]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(
        text=f"[scenario: {scenario}] {question}")]))
    trace, tokens = [], {"in": 0, "out": 0}
    text = None
    for step in range(1, MAX_STEPS + 1):
        resp, meta = llm.chat_step("agent", contents, declarations(), SYSTEM, chain=[model])
        model = meta["model"]
        tokens["in"] += meta.get("in_tokens") or 0
        tokens["out"] += meta.get("out_tokens") or 0
        calls = resp.function_calls or []
        if not calls:
            text = resp.text or ""
            trace.append({"step": step, "type": "answer", "latency_ms": meta["latency_ms"]})
            break
        contents.append(resp.candidates[0].content)
        parts = []
        for call in calls:
            fn = TOOLS.get(call.name, (None,))[0]
            args = {k: v for k, v in (call.args or {}).items() if v not in ("", None)}
            t0 = time.time()
            try:
                result = fn(scenario, **args) if fn else {"error": f"unknown tool {call.name}"}
            except Exception as e:  # a bad argument should not kill the conversation
                result = {"error": f"{type(e).__name__}: {e}"}
            trace.append({"step": step, "type": "tool", "tool": call.name, "args": args,
                          "result": short(result), "latency_ms": int((time.time() - t0) * 1000),
                          "llm_latency_ms": meta["latency_ms"]})
            parts.append(types.Part.from_function_response(name=call.name, response={"result": result}))
        contents.append(types.Content(role="user", parts=parts))
    if text is None:
        text = "I ran out of steps before reaching a confident answer. Try asking more specifically."
    text, cited, bad = check_citations(scenario, text)
    return {"question": question, "answer": text, "citations": cited, "removed_citations": bad, "trace": trace,
            "model": model, "tokens": tokens, "cached": False}


def fallback(scenario: str, question: str, note: str) -> dict:
    res = index.ask_index(scenario, question)
    lines = [f"- {e['from']}-{e['to']} {e['zone'].replace('_', ' ')}: {e['description']} [{e['frames'][0]}]"
             for e in res["episodes"][:12]] or ["No matching frames."]
    text = note + "\n" + "\n".join(lines)
    text, cited, _ = check_citations(scenario, text)
    return {"question": question, "answer": text, "citations": cited, "removed_citations": [],
            "trace": [{"step": 1, "type": "tool", "tool": "query_index", "args": {"question": question},
                       "result": f"{res['count']} frames"}], "model": "none (fallback)", "tokens": {}, "cached": False}
