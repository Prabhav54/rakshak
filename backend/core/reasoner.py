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
PASS_GAP_S = 300  # street sightings closer than this are one pass seen on two patrol laps
KEY_EVENTS = {"FIRST_SEEN", "ENTER", "EXIT", "DWELL", "OBJECT_LEFT", "OBJECT_REMOVED", "CARRIED", "STATE_CHANGE", "HAZARD",
              "LOW_VISIBILITY"}


class LLMAlert(BaseModel):
    kind: Literal["package_theft", "casing", "suspicious_person", "unattended_object", "tailgating",
                  "perimeter_probing", "return_after_warning", "other"]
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


class FocusOutput(BaseModel):
    assessment: str = Field(description="One or two sentences on what this event means")
    alerts: list[LLMAlert]


class ConflictOutput(BaseModel):
    decision: str = Field(description="What the drone should do now, in one sentence")
    recommendation: str = Field(description="What the operator should do about the emergency, in one or two sentences")
    reasoning: str = Field(description="Why, weighing the emergency against flight safety")


def street_passes(mem: Memory, entity_id: str) -> list[int]:
    """Start time of each separate pass along the street. Counting sightings instead of passes made the
    reasoner call casing after two passes (one of them seen twice)."""
    starts, last = [], None
    for sec, zone, _, _ in mem.track.get(entity_id, []):
        if zone != "street":
            continue
        if last is None or sec - last > PASS_GAP_S:
            starts.append(sec)
        last = sec
    return starts


def entity_lines(mem: Memory, max_points: int = 14, only: set[str] | None = None) -> str:
    lines = []
    for e in mem.entities.values():
        if only is not None and e.entity_id not in only:
            continue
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
        passes = street_passes(mem, e.entity_id) if e.kind in ("vehicle", "person") else []
        if passes:
            extra += f" street_passes={len(passes)} (at {', '.join(hhmm(s) for s in passes)})"
        if e.label == "package":
            extra = " still on porch" if e.on_site else " no longer there"
        lines.append(f"- {e.entity_id} {mem.display_name(e)} ({status}){extra}: " + "; ".join(points))
    return "\n".join(lines) or "(none)"


class Reasoner:
    def __init__(self, memory: Memory, chain: str | list = "strong", prompt_version: str = "v3"):
        self.mem = memory
        self.chain = chain
        self.prompt_version = prompt_version
        self.template = (PROMPT / f"reasoner_{prompt_version}.md").read_text()
        # The focused prompt moves with the patrol prompt: v3 added the same three kinds to both.
        self.focus_template = (PROMPT / ("reasoner_focus_v2.md" if prompt_version >= "v3" else "reasoner_focus_v1.md")).read_text()
        self.conflict_template = (PROMPT / "conflict_v1.md").read_text()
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
        record = {"mission_id": mission_id, "trigger": "patrol_end", "ts": now_ts, "prompt_chars": len(prompt)}
        out = self._call("reasoner", prompt, ReasonerOutput, record)
        if out is None:
            return "", []
        record["summary"] = out.mission_summary
        return out.mission_summary, self._publish(out.alerts, record, now_ts, now_sec, alerts, known_frames)

    def focused(self, trigger: str, entity_ids: list[str], now_ts: str, now_sec: int, events: list[Event],
                alerts: list[Alert], known_frames: set[str]) -> list[Alert]:
        """A small call the moment a high-signal event happens, about the entities involved only.
        The patrol-end sweep still runs for slow patterns."""
        involved = set(entity_ids)
        ev_text = "\n".join(
            f"{hhmm(e.sec)} {e.type} {e.entity_id or ''} at {e.zone or '-'} {e.details if e.details else ''} {e.frame_ids[:3]}"
            for e in events if e.entity_id in involved and e.type in KEY_EVENTS | {"ZONE_SIGHTING"})[-40:] or "(none)"
        alert_text = "\n".join(f"{a.alert_id} {a.kind} {a.zone} {hhmm(a.sec)} entities={a.entity_ids}: {a.message}"
                                for a in alerts) or "(none)"
        residents = ", ".join(p["name"] for p in self.site["allowlist"]["people"] + self.site["allowlist"]["vehicles"])
        prompt = (self.focus_template.replace("{site_name}", self.site["name"]).replace("{now}", hhmm(now_sec))
                  .replace("{trigger}", trigger).replace("{residents}", residents).replace("{context}", self.context)
                  .replace("{entities}", entity_lines(self.mem, only=involved)).replace("{events}", ev_text)
                  .replace("{alerts}", alert_text))
        record = {"mission_id": None, "trigger": trigger, "ts": now_ts, "prompt_chars": len(prompt)}
        out = self._call("reasoner_focus", prompt, FocusOutput, record)
        if out is None:
            return []
        record["summary"] = out.assessment
        return self._publish(out.alerts, record, now_ts, now_sec, alerts, known_frames)

    def conflict(self, emergency: Alert, flight: Alert, now_sec: int) -> dict:
        """The drone has to leave (wind, battery) while an emergency is open. Decide and explain."""
        prompt = (self.conflict_template.replace("{site_name}", self.site["name"]).replace("{now}", hhmm(now_sec))
                  .replace("{emergency}", f"{emergency.alert_id} {emergency.severity} {emergency.message} "
                                          f"(recommendation so far: {emergency.recommendation})")
                  .replace("{flight}", f"{flight.alert_id} {flight.severity} {flight.message}")
                  .replace("{context}", self.context))
        record = {"mission_id": None, "trigger": f"conflict {emergency.alert_id}/{flight.alert_id}", "ts": flight.ts,
                  "prompt_chars": len(prompt)}
        out = self._call("conflict", prompt, ConflictOutput, record)
        if out is None:  # still say something sensible: flight safety wins, by rule
            return {"decision": "Return to dock: flight safety limits are not overridden.",
                    "recommendation": "Rely on fixed cameras and the fire service; ask a resident to check from a safe place.",
                    "reasoning": "LLM unavailable; default policy.", "by": "default policy"}
        return out.model_dump() | {"by": record.get("model")}

    def _call(self, job: str, prompt: str, schema, record: dict):
        try:
            out, model, meta = get_llm().complete_json(job, prompt, schema, chain=self.chain)
        except (LLMUnavailable, ValueError) as e:
            record.update(ok=False, error=str(e)[:200])
            self.trace.append(record)
            return None
        record.update(ok=True, model=model, **{k: v for k, v in meta.items() if k != "cached"}, cached=meta.get("cached"),
                      raw=[a.model_dump() for a in getattr(out, "alerts", [])])
        return out

    def _publish(self, raw_alerts, record, now_ts, now_sec, alerts, known_frames) -> list[Alert]:
        model = record.get("model")
        published, dropped = [], []
        out_alerts = raw_alerts
        for a in out_alerts:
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
                recommendation=a.recommendation, model=model, prompt_version=self.prompt_version,
                reasoning=a.reasoning, trigger=record["trigger"],
                thread=[{"ts": now_ts, "sec": now_sec, "kind": a.kind, "severity": a.severity,
                         "text": f"Raised by the reasoner ({record['trigger']}): {a.reasoning}", "by": model}]))
        record["dropped"] = dropped
        record["published"] = [p.alert_id for p in published]
        self.trace.append(record)
        return published

