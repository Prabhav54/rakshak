"""Inject a frame: type what a drone sees, at a time and zone you pick, and watch the agent handle it.

Stateless, so it works on serverless hosting and every visitor gets their own copy of memory: each
request rebuilds memory by replaying the stored day's observations up to the chosen time (rules only,
no LLM, about a second), then runs the injected frames in order on top. The browser keeps the list
of injected frames and sends all of them each time; nothing is written on the server.

Perception of the new text is live (Flash-Lite, prompt v2) with the regex parser as fallback; the zone
is the one the user picked, since there is no real telemetry to fuse.
"""
import json
from pathlib import Path

from backend.core.clock import iso, sec_of_iso
from backend.core.events import EventBuilder
from backend.core.incidents import Incidents
from backend.core.memory import Memory
from backend.core.perception import perceive_texts
from backend.core.pipeline import lighting
from backend.core.rules import SEVERITY_RANK, RuleEngine, load_rules
from backend.core.schemas import Alert, Observation
from backend.core.site import load_site

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
STEP_S = 5


def _load(scenario: str, name: str):
    return json.loads((PROCESSED / scenario / f"{name}.json").read_text())


def replay_until(scenario: str, until_sec: int):
    """Memory, event builder and rule engine as they stood at until_sec on the stored day."""
    mem = Memory()
    builder = EventBuilder(mem)
    engine = RuleEngine(load_rules(), mem)
    telemetry = {f["frame_id"]: f["telemetry"] for f in _load(scenario, "frames")}
    last_tel = None
    for o in _load(scenario, "observations"):
        if o["sec"] > until_sec:
            break
        obs = Observation(**{k: v for k, v in o.items() if k in Observation.model_fields})
        last_tel = telemetry.get(o["frame_id"], last_tel)
        for ev in builder.process(obs, last_tel):
            engine.evaluate(ev)
    return mem, builder, engine, last_tel


def stored_incidents(scenario: str, before_sec: int, builder: EventBuilder) -> Incidents:
    """The day's real alerts up to the chosen time, pointed at the replayed entities. Entity ids are matched
    through the alert's evidence frames, so they stay right even if the replay numbers entities differently."""
    alerts = []
    for a in _load(scenario, "alerts"):
        if a["sec"] >= before_sec:
            continue
        alert = Alert(**a)
        prefixes = {e[0] for e in alert.entity_ids}
        replayed = [e for f in alert.evidence_frame_ids for e in builder.frame_entities.get(f) or []
                    if e and e[0] in prefixes]
        if replayed:
            alert.entity_ids = list(dict.fromkeys(replayed))
        alerts.append(alert)
    return Incidents(sorted(alerts, key=lambda a: a.sec))


def inject(scenario: str, time_hhmm: str, frames: list[dict], use_llm: bool = True) -> dict:
    """frames: [{"description": str, "zone": str}], in order, 5 s apart starting at time_hhmm."""
    zones = {z["id"] for z in load_site()["zones"]}
    date = _load(scenario, "meta")["date"]
    h, m = (int(x) for x in time_hhmm.split(":"))
    start = h * 3600 + m * 60
    mem, builder, engine, tel = replay_until(scenario, start - 1)
    known_before = set(mem.entities)
    incidents = stored_incidents(scenario, start, builder)
    builder.prior_incident = incidents.prior
    new_count = 0
    parsed = perceive_texts([f["description"] for f in frames], use_llm=use_llm, prompt_version="v2")

    steps = []
    for k, f in enumerate(frames):
        zone = f["zone"] if f["zone"] in zones else "driveway"
        sec = start + k * STEP_S
        reading, parsed_by = parsed[f["description"]]
        frame_id = f"{scenario}-inject-{k + 1:02d}"
        obs = Observation(frame_id=frame_id, ts=iso(date, sec), sec=sec, mission_id="INJECT", zone=zone,
                          objects=reading.objects, lighting=lighting(sec), visibility=reading.visibility,
                          raw_description=f["description"], perceived_by=parsed_by)
        t = dict(tel or {}, mission_id="INJECT", phase="HOVER", battery_pct=80.0, wind_mps=3.0, gps_ok=True)
        log_from = len(builder.logs)
        events = builder.process(obs, t)
        cards = []
        for ev in events:
            for alert, rule in engine.evaluate(ev):
                new_count += 1
                alert.alert_id = f"T-{new_count:02d}"  # "try" alerts never clash with the day's own ids
                target = incidents.target(alert, rule)
                card = {"severity": alert.severity, "message": alert.message, "rule_id": alert.rule_id,
                        "recommendation": alert.recommendation, "incident": None, "minor": False}
                if target:
                    incidents.fold(target, alert, rule)
                    card |= {"incident": target.alert_id, "incident_severity": target.severity,
                             "minor": SEVERITY_RANK[alert.severity] < SEVERITY_RANK[target.severity]}
                else:
                    alert.thread = []
                    incidents.alerts.append(alert)
                cards.append(card)
        matched = []
        for eid in dict.fromkeys(e for e in builder.frame_entities.get(frame_id) or [] if e):
            e = mem.entities[eid]
            matched.append({"id": eid, "name": mem.display_name(e), "new": eid not in known_before,
                            "first_seen": e.first_seen[11:16], "sightings": len(e.sightings),
                            "status": e.known_as or (f"expected: {e.expected}" if e.expected else "unknown"),
                            "carrying": e.carrying})
            known_before.add(eid)
        steps.append({
            "frame_id": frame_id, "time": iso(date, sec)[11:19], "zone": zone, "perceived_by": parsed_by,
            "objects": [o.model_dump(exclude_none=True) for o in reading.objects], "visibility": reading.visibility,
            "entities": matched,
            "events": [{"type": e.type, "entity_id": e.entity_id, "zone": e.zone, "details": e.details} for e in events],
            "logs": [l.text for l in builder.logs[log_from:]],
            "alerts": cards,
            "suppressed": [d for d in engine.decisions if d.get("ts") == obs.ts],
        })
    return {"scenario": scenario, "replayed_until": iso(date, start - 1)[11:16], "steps": steps}
