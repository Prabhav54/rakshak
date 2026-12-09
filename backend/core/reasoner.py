"""Brain 2: an LLM that reads the day's memory at the end of each mission and flags patterns.

Guardrails:
- it only adds alerts; it can never change or remove a rule alert
- every alert must cite frame ids that exist in memory, otherwise it is dropped
- alerts under MIN_CONFIDENCE are kept as notes, not published
- it can't re-raise a kind of alert that already exists for the same entities
"""
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from backend.core.clock import hhmm
from backend.core.memory import Memory
from backend.core.schemas import Alert, Event
from backend.core.site import load_site
from backend.llm.gemini import LLMUnavailable, get_llm

PROMPT = Path(__file__).resolve().parents[2] / "prompts"
MIN_CONFIDENCE = 0.5
KEY_EVENTS = {"FIRST_SEEN", "ENTER", "EXIT", "DWELL", "OBJECT_LEFT", "OBJECT_REMOVED", "STATE_CHANGE", "HAZARD",
              "LOW_VISIBILITY"}


class LLMAlert(BaseModel):
    kind: Literal["package_theft", "casing", "suspicious_person", "unattended_object", "other"]
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    zone: str | None = Field(None, description="zone id from the site, e.g. front_porch")
    message: str
    evidence_frame_ids: list[str]
    entity_ids: list[str] = []
    confidence: float = Field(ge=0, le=1)
    recommendation: str
    reasoning: str = Field(description="One or two sentences: which facts in the timeline led to this")


class ReasonerOutput(BaseModel):
    mission_summary: str
    alerts: list[LLMAlert]


def entity_lines(mem: Memory, max_points: int = 14) -> str:
    lines = []
    for e in mem.entities.values():
        if e.kind == "object" and e.label == "gate":
            continue
        track = mem.track.get(e.entity_id, [])
        points, last = [], None
        for sec, zone, action, fid in track:
            key = (zone, action, sec // 300)
            if key != last:
                points.append(f"{hhmm(sec)} {zone} {action} [{fid}]")
                last = key
        if len(points) > max_points:
            points = points[:4] + ["..."] + points[-(max_points - 5):]
        status = e.known_as and f"RESIDENT/known: {e.known_as}" or e.expected and f"expected: {e.expected}" or "unknown"
        extra = f" entries={len(e.entries)} exits={len(e.exits)}" if e.kind == "vehicle" else ""
        if e.label == "package":
            extra = " still on porch" if e.on_site else " no longer there"
        lines.append(f"- {e.entity_id} {mem.display_name(e)} ({status}){extra}: " + "; ".join(points))
    return "\n".join(lines) or "(none)"


class Reasoner:
    def __init__(self, memory: Memory, chain: str | list = "strong", prompt_version: str = "v1"):
        self.mem = memory
        self.chain = chain
        self.template = (PROMPT / f"reasoner_{prompt_version}.md").read_text()
        self.count = 0
        self.trace: list[dict] = []
        site = load_site()
        self.site = site
        self.context = "\n".join(site["owner_context"]["notes"] + [f"Quiet hours {site['quiet_hours']['from']}-{site['quiet_hours']['to']}."])

    def run(self, mission_id: str, now_ts: str, now_sec: int, events: list[Event], alerts: list[Alert],
            earlier_summaries: list[str], known_frames: set[str]) -> tuple[str, list[Alert]]:
        ev_text = "\n".join(
            f"{hhmm(e.sec)} {e.type} {e.entity_id or ''} at {e.zone or '-'} {e.details if e.details else ''} {e.frame_ids[:3]}"
            for e in events if e.type in KEY_EVENTS) or "(no notable events)"
        alert_text = "\n".join(f"{a.alert_id} {a.kind} {a.zone} {hhmm(a.sec)} entities={a.entity_ids}: {a.message}"
                               for a in alerts) or "(none)"
        residents = ", ".join(p["name"] for p in self.site["allowlist"]["people"] + self.site["allowlist"]["vehicles"])
        expected = ", ".join(f"{v['who']} {v['from']}-{v['to']}" for v in self.site["owner_context"]["expected_visitors"])
        prompt = (self.template.replace("{site_name}", self.site["name"]).replace("{mission_id}", mission_id)
                  .replace("{now}", hhmm(now_sec)).replace("{residents}", residents).replace("{expected}", expected)
                  .replace("{context}", self.context)
                  .replace("{earlier}", "\n".join(earlier_summaries) or "(first mission of the day)")
                  .replace("{entities}", entity_lines(self.mem)).replace("{events}", ev_text)
                  .replace("{alerts}", alert_text))
        record = {"mission_id": mission_id, "ts": now_ts, "prompt_chars": len(prompt)}
        try:
            out, model, meta = get_llm().complete_json("reasoner", prompt, ReasonerOutput, chain=self.chain)
        except (LLMUnavailable, ValueError) as e:
            record.update(ok=False, error=str(e)[:200])
            self.trace.append(record)
            return "", []
        record.update(ok=True, model=model, **{k: v for k, v in meta.items() if k != "cached"}, cached=meta.get("cached"),
                      raw=[a.model_dump() for a in out.alerts], summary=out.mission_summary)

        published, dropped = [], []
        for a in out.alerts:
            evidence = [f for f in a.evidence_frame_ids if f in known_frames]
            if not evidence:
                dropped.append((a.message, "no valid evidence frames"))
                continue
            if a.confidence < MIN_CONFIDENCE:
                dropped.append((a.message, f"confidence {a.confidence} below {MIN_CONFIDENCE}"))
                continue
            # Same kind in the same place, or anything about an entity that already has an alert in
            # the last hour, is a follow-up on a known incident rather than a new one.
            dup = next((x for x in alerts + published
                        if (x.kind == a.kind and (set(x.entity_ids) & set(a.entity_ids) or x.zone == a.zone))
                        or (set(x.entity_ids) & set(a.entity_ids) and now_sec - x.sec < 3600)), None)
            if dup:
                dropped.append((a.message, f"duplicate of {dup.alert_id}"))
                continue
            self.count += 1
            zone = a.zone if a.zone in {z["id"] for z in self.site["zones"]} else None
            published.append(Alert(
                alert_id=f"L-{self.count:03d}", ts=now_ts, sec=now_sec, kind=a.kind, severity=a.severity,
                category="security", source="llm", zone=zone, message=a.message, evidence_frame_ids=evidence,
                entity_ids=[e for e in a.entity_ids if e in self.mem.entities], confidence=a.confidence,
                recommendation=a.recommendation))
        record["dropped"] = dropped
        record["published"] = [p.alert_id for p in published]
        self.trace.append(record)
        return out.mission_summary, published

