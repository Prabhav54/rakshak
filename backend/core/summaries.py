"""Hierarchical memory: frames -> 5-minute windows -> missions -> the day.

Windows are built without an LLM (they are just the log lines grouped). Mission summaries come
from the reasoner. The day digest is one LLM call over the mission summaries and alerts, which is
how the agent can talk about a whole day without reading thousands of frames.
"""
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from backend.core.clock import hhmm
from backend.core.schemas import Alert, LogLine
from backend.llm.gemini import LLMUnavailable, get_llm

PROMPT = Path(__file__).resolve().parents[2] / "prompts" / "digest_v1.md"


class Digest(BaseModel):
    digest: str
    one_sentence: str


def window_summaries(logs: list[LogLine], minutes: int = 5) -> list[dict]:
    buckets: dict[int, list[LogLine]] = defaultdict(list)
    for line in logs:
        buckets[line.sec // (minutes * 60)].append(line)
    out = []
    for b in sorted(buckets):
        lines = buckets[b]
        text = "; ".join(dict.fromkeys(l.text.rsplit(",", 1)[0] for l in lines))
        out.append({"level": "window", "from": hhmm(b * minutes * 60), "to": hhmm((b + 1) * minutes * 60),
                    "text": text, "frame_ids": [l.frame_id for l in lines][:6]})
    return out


def fallback_mission_summary(mission_id: str, logs: list[LogLine], alerts: list[Alert]) -> str:
    notable = list(dict.fromkeys(l.text for l in logs))[:6]
    text = f"{mission_id}: " + ("; ".join(notable) if notable else "routine patrol, nothing notable")
    if alerts:
        text += f". Alerts: " + "; ".join(a.message for a in alerts)
    return text


def day_digest(date: str, mission_summaries: list[dict], alerts: list[Alert], entities: list[dict], chain="strong") -> dict:
    missions = "\n".join(f"{m['mission_id']} ({m['from']}-{m['to']}): {m['text']}" for m in mission_summaries)
    alert_lines = "\n".join(f"{hhmm(a.sec)} {a.severity} [{a.source}] {a.message}" for a in alerts)
    entity_lines = "\n".join(f"{e['entity_id']} {e['name']}{' (' + e['known_as'] + ')' if e.get('known_as') else ''}"
                             for e in entities)
    prompt = (PROMPT.read_text().replace("{date}", date).replace("{missions}", missions)
              .replace("{alerts}", alert_lines or "(none)").replace("{entities}", entity_lines))
    try:
        d, model, _ = get_llm().complete_json("digest", prompt, Digest, chain=chain)
        return {"digest": d.digest, "one_sentence": d.one_sentence, "model": model}
    except (LLMUnavailable, ValueError):
        crit = [a for a in alerts if a.severity in ("CRITICAL", "EMERGENCY")]
        one = (f"{len(mission_summaries)} patrols on {date} logged {len(entities)} entities and raised "
               f"{len(alerts)} alerts, {len(crit)} of them critical or emergency.")
        return {"digest": missions, "one_sentence": one, "model": "fallback"}
