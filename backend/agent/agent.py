"""The analyst agent: answers follow-up questions about the day by calling tools.

The loop is deliberately plain:
    ask Gemini (with tool definitions) -> if it asks for tools, run them and send results back
    -> repeat until it answers in text, or MAX_STEPS is reached.
Every step goes into a trace that the UI shows. Frame ids cited in the answer are checked against
the index; anything not in the index is removed and flagged, so the agent can't invent evidence.
For "should I worry?" questions, alert_guard reads the open alerts for the asked time window first and
makes sure the answer leads with them, so the agent can never reassure the owner past an open alert.
"""
import json
import re
import time
from pathlib import Path

from google.genai import types

from backend.agent.tools import REQUIRED, TOOLS, _load
from backend.core.clock import to_sec
from backend.index import query as index
from backend.llm.gemini import CHAINS, LLMUnavailable, get_llm

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = (ROOT / "prompts" / "agent_v3.md").read_text()
CACHE_PATH = ROOT / "data" / "processed" / "agent_cache.json"
MAX_STEPS = 6
SERIOUS = ("EMERGENCY", "CRITICAL", "WARNING")
CONCERN_RE = re.compile(r"\b(worr(y|ied|ying)|concern(ed)?|(should i|i should|i need to) know|safe|all clear|"
                        r"anything (unusual|wrong|important|bad)|everything (ok|okay|fine|alright|normal))\b", re.I)
REASSURE_RE = re.compile(r"[^.\n]*\b(no (cause|reason|need) (for|to) (worry|concern|be concerned)|nothing to worry|"
                         r"not (to )?worry|all clear|everything (is|was|looks) (fine|normal|ok|okay)|"
                         r"no (serious |major |real )?(threats?|issues|incidents|concerns))\b[^.\n]*[.!]?", re.I)
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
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


def asked_window(question: str) -> tuple[int, int]:
    """The time window a question asks about: two times, 'after/since X', 'before/until X', else the whole day."""
    secs = [to_sec(f"{h}:{m}") for h, m in TIME_RE.findall(question)]
    q = question.lower()
    if len(secs) >= 2:
        return min(secs[:2]), max(secs[:2]) + 60
    if secs and re.search(r"\b(before|until|till)\b", q):
        return 0, secs[0]
    if secs and re.search(r"\b(after|since|from)\b", q):
        return secs[0], 86400
    return 0, 86400


def open_alerts(scenario: str, question: str) -> list[dict]:
    a, b = asked_window(question)
    return [x for x in _load(scenario, "alerts")
            if x["status"] == "open" and x["severity"] in SERIOUS and a <= x["sec"] < b]


def alert_guard(scenario: str, question: str, text: str) -> tuple[str, list[dict], bool]:
    """If the owner asks whether to worry and serious alerts are open, the answer must lead with them.
    A reassuring sentence is removed and the open alerts are put first. Returns (text, alerts, changed)."""
    if not CONCERN_RE.search(question):
        return text, [], False
    alerts = open_alerts(scenario, question)
    if not alerts:
        return text, [], False
    if any(x["alert_id"] in text for x in alerts) and not REASSURE_RE.search(text):
        return text, alerts, False
    rest = REASSURE_RE.sub("", text).strip()
    n = len(alerts)
    head = (f"Yes, you should check this: {n} serious alert{'s are' if n > 1 else ' is'} still open.\n" +
            "\n".join(f"- {x['alert_id']} {x['severity']}: {x['message']}" for x in alerts))
    return head + ("\n\n" + rest if rest else ""), alerts, True


def guarded(scenario: str, question: str, out: dict) -> dict:
    text, alerts, changed = alert_guard(scenario, question, out.get("answer", ""))
    if alerts:
        out["trace"] = out.get("trace", []) + [{"step": 0, "type": "guard", "tool": "alert_guard",
                                                "note": f"{len(alerts)} open serious alerts; answer "
                                                        f"{'rewritten to lead with them' if changed else 'already led with them'}"}]
    out["answer"] = text
    return out


def answer(scenario: str, question: str, history: list[dict] | None = None) -> dict:
    """Answer with one model from start to finish. If it fails mid-way, start over on the next one:
    a conversation that already holds one model's function calls can't be continued by another."""
    t_start = time.time()
    notes = []
    for model in CHAINS["fast"]:
        try:
            out = run_loop(scenario, question, history, model, hint=alert_hint(scenario, question))
        except LLMUnavailable:
            notes.append({"step": 0, "type": "retry", "note": f"{model} unavailable, trying the next model"})
            continue
        out["trace"] = notes + out["trace"]
        out["latency_ms"] = int((time.time() - t_start) * 1000)
        return guarded(scenario, question, out)
    return guarded(scenario, question, fallback(scenario, question, "The AI model is unavailable right now (free-tier quota). "
                                        "Here is what the index returns for your question:"))


def alert_hint(scenario: str, question: str) -> str:
    """Open serious alerts, read before the model answers a 'should I worry' question."""
    if not CONCERN_RE.search(question):
        return ""
    alerts = open_alerts(scenario, question)
    if not alerts:
        return ""
    return (" [open alerts in this window: " + "; ".join(f"{x['alert_id']} {x['severity']} {x['message']}"
                                                         for x in alerts) +
            ". Lead with these. Do not say there is nothing to worry about.]")


def run_loop(scenario: str, question: str, history: list[dict] | None, model: str, hint: str = "") -> dict:
    llm = get_llm()
    contents = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])]) for h in history or []]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(
        text=f"[scenario: {scenario}] {question}{hint}")]))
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
