"""Tools the analyst agent can call. Each returns small, plain JSON so answers stay grounded and cheap."""
import json
from functools import lru_cache
import random
from pathlib import Path

from backend.core.clock import hhmm, to_sec
from backend.index import query as index

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"


@lru_cache(maxsize=64)
def _load(scenario: str, name: str):
    return json.loads((PROCESSED / scenario / f"{name}.json").read_text())


def query_index(scenario: str, question: str = "", start: str = "", end: str = "", object: str = "",
                zone: str = "", entity_id: str = "") -> dict:
    if question:
        res = index.ask_index(scenario, question)
    else:
        labels = index.SYNONYMS.get(object.lower()) if object else None
        rows = index.search(scenario, start=start or None, end=end or None, labels=labels, zone=zone or None,
                            entity=entity_id or None)
        res = {"filters": {"start": start, "end": end, "object": object, "zone": zone, "entity": entity_id},
               "count": len(rows), "episodes": index.episodes(rows), "frames": rows, "mode": "filters"}
    eps = res["episodes"] or [{"from": f["time"], "to": f["time"], "zone": f["zone"], "description": f["description"],
                               "frames": [f["frame_id"]], "n_frames": 1} for f in res["frames"][:15]]
    return {"filters": res["filters"], "matching_frames": res["count"], "mode": res["mode"],
            "episodes": [{"from": e["from"], "to": e["to"], "zone": e["zone"], "what": e["description"],
                          "entities": e.get("entity_ids"), "example_frames": e["frames"][:2], "n_frames": e["n_frames"]}
                         for e in eps[:25]],
            "truncated": len(eps) > 25}


def semantic_search(scenario: str, text: str) -> dict:
    return {"results": [{"frame_id": r["frame_id"], "time": r["time"], "zone": r["zone"],
                         "description": r["description"], "score": r["score"]}
                        for r in index.semantic_search(scenario, text, k=8)]}


def moves(scenario: str, entity_id: str, kind: str) -> list[dict]:
    """Entries or exits with the frame that shows each one, so citations match the claim."""
    return [{"time": ev["ts"][11:16], "frame": ev["frame_ids"][0]} for ev in _load(scenario, "events")
            if ev["entity_id"] == entity_id and ev["type"] == kind]


def list_entities(scenario: str, kind: str = "") -> dict:
    out = []
    for e in _load(scenario, "entities"):
        if kind and e["kind"] != kind:
            continue
        out.append({"id": e["entity_id"], "name": e["name"], "kind": e["kind"], "status": e.get("known_as") or
                    (f"expected: {e['expected']}" if e.get("expected") else "unknown"),
                    "first_seen": e["first_seen"][11:16], "last_seen": e["last_seen"][11:16],
                    "entries": moves(scenario, e["entity_id"], "ENTER"), "exits": moves(scenario, e["entity_id"], "EXIT"),
                    "zones": e["zones_visited"], "frames_seen": len(e["sightings"]),
                    "first_seen_frame": e["sightings"][0]})
    # Counted here so the model reports totals instead of counting a list (Flash-Lite once said
    # "two vehicles entered" next to a list showing one).
    totals = {"listed": len(out), "with_entries": sum(1 for x in out if x["entries"]),
              "total_entries": sum(len(x["entries"]) for x in out),
              "total_exits": sum(len(x["exits"]) for x in out)}
    entered = [f'{x["name"]} ({len(x["entries"])}x)' for x in out if x["entries"]]
    totals["in_words"] = (f'{len(entered)} of the {len(out)} listed entered the property today: {", ".join(entered)}.'
                          if entered else f"None of the {len(out)} listed entered the property today.")
    return {"totals": totals, "entities": out}


FIXTURES = {"gate", "garage door", "dock lid"}
GROUPS = {"vehicle": "vehicles", "person": "people", "animal": "animals", "hazard": "hazards", "object": "items"}


def inventory(scenario: str) -> dict:
    """Everything that was detected, grouped. 'Objects' in a question means all of it, not just kind=object."""
    groups: dict[str, list] = {g: [] for g in [*GROUPS.values(), "fixtures"]}
    for e in _load(scenario, "entities"):
        group = GROUPS.get(e["kind"], "items")
        if e["kind"] == "object" and e["name"].lower() in FIXTURES:
            group = "fixtures"
        groups[group].append({"id": e["entity_id"], "name": e["name"], "first_seen": e["first_seen"][11:16],
                              "first_frame": e["sightings"][0], "frames_seen": len(e["sightings"])})
    counts = {g: len(v) for g, v in groups.items() if v}
    words = ", ".join(f"{n} {g}" for g, n in counts.items())
    return {"scenario": scenario, "counts": counts, "in_words": f"{sum(counts.values())} distinct things tracked: {words}.",
            "groups": {g: v for g, v in groups.items() if v}}


def list_objects(scenario: str, source: str = "day") -> dict:
    """source='video' answers for the real-video clip, whatever scenario the user is looking at."""
    out = inventory(scenario)
    if source == "video" and not scenario.startswith("video"):
        out["real_video_clip"] = inventory("video_bay") | {
            "note": "The real-video clip (a warehouse loading bay, 18 s) is separate from this scripted day. "
                    "Parked cars along the street are one entity: the drone pans, so separate cars cannot be told apart."}
    return out


def get_entity(scenario: str, entity_id: str) -> dict:
    e = next((x for x in _load(scenario, "entities") if x["entity_id"] == entity_id.upper()), None)
    if not e:
        return {"error": f"no entity {entity_id}"}
    eps = index.episodes(index.search(scenario, entity=e["entity_id"], limit=1000))
    return {"id": e["entity_id"], "name": e["name"], "kind": e["kind"], "signature": e["signature"],
            "status": e.get("known_as") or e.get("expected") or "unknown",
            "entries": moves(scenario, e["entity_id"], "ENTER"), "exits": moves(scenario, e["entity_id"], "EXIT"),
            "sightings": [{"from": x["from"], "to": x["to"], "zone": x["zone"], "frames": x["frames"][:2]} for x in eps[:30]]}


def get_timeline(scenario: str, start: str, end: str) -> dict:
    a, b = to_sec(start), to_sec(end)
    lines = [l for l in _load(scenario, "logs") if a <= l["sec"] < b]
    alerts = [x for x in _load(scenario, "alerts") if a <= x["sec"] < b]
    return {"log": [f"{l['text']} [{l['frame_id']}]" for l in lines][:60],
            "alerts": [f"{x['alert_id']} {x['severity']} {x['message']}" for x in alerts]}


def get_summary(scenario: str, level: str = "day", key: str = "") -> dict:
    s = _load(scenario, "summaries")
    if level == "day":
        return s["day"] | {"missions": [f"{m['mission_id']} {m['from']}-{m['to']}" for m in s["missions"]]}
    if level == "mission":
        ms = [m for m in s["missions"] if not key or m["mission_id"] == key.upper()]
        return {"missions": [{"id": m["mission_id"], "from": m["from"], "to": m["to"], "summary": m["text"]} for m in ms]}
    return {"windows": [w for w in s["windows"] if not key or w["from"] <= key < w["to"]][:40]}


def list_alerts(scenario: str, severity: str = "", source: str = "") -> dict:
    out = []
    for a in _load(scenario, "alerts"):
        if severity and a["severity"] != severity.upper():
            continue
        if source and a["source"] != source:
            continue
        out.append({"id": a["alert_id"], "time": hhmm(a["sec"]), "severity": a["severity"], "source": a["source"],
                    "kind": a["kind"], "message": a["message"], "evidence": a["evidence_frame_ids"][:3]})
    return {"alerts": out}


def explain_alert(scenario: str, alert_id: str) -> dict:
    a = next((x for x in _load(scenario, "alerts") if x["alert_id"] == alert_id.upper()), None)
    if not a:
        return {"error": f"no alert {alert_id}"}
    frames = {f["frame_id"]: f for f in _load(scenario, "frames")}
    evidence = [{"frame_id": fid, "time": hhmm(frames[fid]["sec"]), "zone": frames[fid]["zone"],
                 "description": frames[fid]["description"]} for fid in a["evidence_frame_ids"][:6] if fid in frames]
    why = {}
    if a["source"] == "rule":
        import yaml
        rules = yaml.safe_load((ROOT / "data" / "rules.yaml").read_text())["rules"]
        why["rule"] = next((r for r in rules if r["id"] == a["rule_id"]), None)
    else:
        for t in _load(scenario, "reasoner_trace"):
            for raw in t.get("raw", []):
                if raw["message"] == a["message"]:
                    why["reasoner"] = {"reasoning": raw["reasoning"], "confidence": raw["confidence"], "model": t.get("model")}
    actions = [x for x in _load(scenario, "actions") if x["alert_id"] == a["alert_id"]]
    return {"alert": {k: a[k] for k in ("alert_id", "ts", "kind", "severity", "source", "message", "recommendation",
                                        "confidence")}, "evidence": evidence, "why": why, "actions_taken": actions}


def dispatch_verification(scenario: str, zone: str) -> dict:
    """Send the drone to look at a zone right now (end of the recorded day) and report what it sees."""
    from backend.sim import scenarios
    from backend.sim.flight import hover_frames
    from backend.core.perception import regex_parse
    zones = {z for z in index.ZONE_WORDS.values()}
    zone = index.ZONE_WORDS.get(zone.lower().replace("_", " "), zone)
    if zone not in zones:
        return {"error": f"unknown zone {zone}"}
    day = scenarios.load(scenario)
    last = _load(scenario, "frames")[-1]
    start = last["sec"] + 60
    frames = hover_frames(day, "LIVE", zone, start, 20, 80, 3.0, random.Random(start))
    seen = []
    for f, _ in frames:
        objs = regex_parse("x", f["description"]).objects
        seen.append({"time": f["ts"][11:19], "description": f["description"],
                     "objects": [o.label for o in objs]})
    return {"mission": "LIVE verification (simulated)", "zone": zone, "frames": seen,
            "note": "Simulated flight over the scripted world at the current time."}


TOOLS = {
    "query_index": (query_index, "Search the frame index. Pass `question` in plain words (e.g. 'show all truck events', "
                    "'people at the gate after 22:00') or explicit filters. Returns episodes with frame ids.",
                    {"question": "string", "start": "string HH:MM", "end": "string HH:MM", "object": "string",
                     "zone": "string zone id", "entity_id": "string"}),
    "semantic_search": (semantic_search, "Meaning-based search over frame descriptions when keywords might miss "
                        "(e.g. 'someone taking a parcel').", {"text": "string"}),
    "list_entities": (list_entities, "List every tracked entity today (people, vehicles, animals, objects) with "
                      "status, entry/exit counts and zones. Use for 'what was seen', counts, residents.",
                      {"kind": "string: person|vehicle|animal|object|hazard or empty"}),
    "list_objects": (list_objects, "Everything detected, grouped as vehicles / people / animals / hazards / items / "
                     "fixtures, with counts and first-seen times. Use for any 'what objects / what was seen' question. "
                     "source='video' gives the real-video clip.", {"source": "string: day|video"}),
    "get_entity": (get_entity, "Full history of one entity: entries, exits, every sighting episode with frame ids.",
                   {"entity_id": "string like V-003"}),
    "get_timeline": (get_timeline, "Log lines and alerts between two times.", {"start": "HH:MM", "end": "HH:MM"}),
    "get_summary": (get_summary, "Summaries: level 'day' (digest + one sentence), 'mission' (per patrol, key = "
                    "mission id optional), or 'window' (5-minute, key = HH:MM).", {"level": "string", "key": "string"}),
    "list_alerts": (list_alerts, "All alerts today, optionally filtered by severity or source (rule|llm).",
                    {"severity": "string", "source": "string"}),
    "explain_alert": (explain_alert, "Why an alert was raised: the rule or the reasoner's reasoning, evidence frames, "
                      "and actions taken.", {"alert_id": "string like A-002 or L-001"}),
    "dispatch_verification": (dispatch_verification, "Fly the drone (simulated) to a zone now and report what it sees. "
                              "Use when the recorded evidence is not enough.", {"zone": "string zone id"}),
}
REQUIRED = {"semantic_search": ["text"], "get_entity": ["entity_id"], "get_timeline": ["start", "end"],
            "explain_alert": ["alert_id"], "dispatch_verification": ["zone"]}
