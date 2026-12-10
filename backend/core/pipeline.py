"""Run a whole day through the agent, frame by frame, in time order.

    python -m backend.core.pipeline day1                 # full run (LLM perception + reasoner)
    python -m backend.core.pipeline day1 --rules-only    # ablation: no reasoner
    python -m backend.core.pipeline day1 --no-llm        # ablation: regex perception, no reasoner

For each frame: fuse telemetry -> zone, perceive objects, update memory, derive events, check rules,
run actions (which may add verification frames to the queue). High-signal events (a parcel picked up by
a stranger, an unknown car passing again) get a focused reasoner call straight away, and at the end of
each patrol the reasoner reads the whole memory for slower patterns. Everything is written to
data/processed/<day>/.
"""
import argparse
import heapq
import json
import time
from pathlib import Path

from backend.core.actions import Actions
from backend.core.clock import hhmm, sec_of_iso
from backend.core.events import EventBuilder
from backend.core.fusion import frame_zone
from backend.core.memory import Memory
from backend.core.perception import perceive_texts
from backend.core.reasoner import Reasoner, street_passes
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import Alert, Observation
from backend.core.summaries import day_digest, fallback_mission_summary, window_summaries
from backend.sim import scenarios

ROOT = Path(__file__).resolve().parents[2]
SCEN = ROOT / "data" / "scenarios"


SEVERITY_RANK = {"INFO": 0, "WARNING": 1, "CRITICAL": 2, "EMERGENCY": 3}
FLIGHT_LIMITS = {"high_wind", "low_battery", "gps_loss"}


def step(alert: Alert, kind: str, text: str, by: str | None = None, **extra) -> dict:
    return {"ts": alert.ts, "sec": alert.sec, "step": kind, "kind": alert.kind, "severity": alert.severity,
            "text": text, "by": by} | extra


def lighting(sec: int) -> str:
    return "night" if sec < 6.5 * 3600 or sec >= 18.5 * 3600 else "day"


class DayRun:
    def __init__(self, name: str, use_llm=True, use_reasoner=True, reasoner_chain="strong",
                 perception_prompt="v2", reasoner_prompt="v3", frames_override=None, verbose=True, write=True,
                 event_triggers=True, out_name=None):
        self.name = name
        self.out_name = out_name or name  # ablation runs write elsewhere so the shipped outputs stay
        self.day = scenarios.load(name)
        self.use_llm = use_llm
        self.use_reasoner = use_reasoner and use_llm
        self.perception_prompt = perception_prompt
        self.verbose = verbose
        self.write = write
        self.frames = frames_override or [json.loads(l) for l in open(SCEN / f"{name}.jsonl")]
        self.mem = Memory()
        self.builder = EventBuilder(self.mem)
        self.engine = RuleEngine(load_rules(), self.mem)
        self.actions = Actions(self.day, self.day["seed"])
        self.reasoner = Reasoner(self.mem, chain=reasoner_chain, prompt_version=reasoner_prompt)
        self.observations: list[Observation] = []
        self.frame_rows: list[dict] = []
        self.alerts = []
        self.mission_summaries: list[dict] = []
        self.readings: dict = {}
        self.skipped_for_verification = 0
        self.event_triggers = event_triggers
        self.triggered: set[tuple] = set()
        self.passes_seen: dict[str, int] = {}
        self.verifying: dict[str, Alert] = {}  # verification mission id -> the alert it is checking

    def say(self, *a):
        if self.verbose:
            print(*a)

    def perceive(self, descriptions: list[str]):
        todo = [d for d in descriptions if d not in self.readings]
        if todo:
            self.readings.update(perceive_texts(todo, use_llm=self.use_llm, prompt_version=self.perception_prompt))

    def run(self) -> dict:
        t0 = time.time()
        self.say(f"[{self.name}] perceiving {len(self.frames)} frames "
                 f"({len(set(f['description'] for f in self.frames))} unique descriptions)")
        self.perceive([f["description"] for f in self.frames])

        queue = [(sec_of_iso(f["ts"]), i, f) for i, f in enumerate(self.frames)]
        heapq.heapify(queue)
        order = len(queue)
        hold: tuple[int, int] | None = None  # (from, to) window when the patrol is paused for a verification
        patrol, patrol_start, patrol_events_from, patrol_alerts_from, patrol_logs_from = None, None, 0, 0, 0

        while queue:
            sec, _, fr = heapq.heappop(queue)
            mission = fr["mission_id"]
            is_patrol = mission.startswith("P")
            if is_patrol and hold and hold[0] <= sec < hold[1]:
                self.skipped_for_verification += 1
                continue

            if is_patrol and mission != patrol:
                if patrol:
                    self.end_mission(patrol, patrol_start, last_obs, patrol_events_from, patrol_alerts_from,
                                     patrol_logs_from)
                patrol, patrol_start = mission, sec
                patrol_events_from = len(self.builder.events)
                patrol_alerts_from, patrol_logs_from = len(self.alerts), len(self.builder.logs)

            t = fr["telemetry"]
            reading, parsed_by = self.readings[fr["description"]]
            # Verification frames belong to the patrol they interrupted, so memory treats them as one flight.
            obs = Observation(frame_id=fr["frame_id"], ts=fr["ts"], sec=sec, mission_id=t.get("parent_mission", mission),
                              zone=frame_zone(t), objects=reading.objects, lighting=lighting(sec),
                              visibility=reading.visibility, raw_description=fr["description"], perceived_by=parsed_by)
            last_obs = obs
            self.observations.append(obs)
            self.frame_rows.append({"frame_id": fr["frame_id"], "ts": fr["ts"], "sec": sec, "mission_id": mission,
                                    "parent_mission": t.get("parent_mission", mission), "zone": obs.zone,
                                    "description": fr["description"], "telemetry": t, "lighting": obs.lighting,
                                    "visibility": obs.visibility})

            new_events = self.builder.process(obs, t)
            for ev in new_events:
                for alert, rule in self.engine.evaluate(ev):
                    target = self.escalation_target(alert, rule)
                    if target:
                        self.engine.count -= 1  # folded into an existing alert, so its id is free again
                        self.escalate(target, alert, rule)
                    else:
                        alert.thread = [step(alert, "raised", alert.message, rule.id)]
                        self.alerts.append(alert)
                        self.say(f"  ALERT {alert.severity:9s} {alert.message}")
                        target = alert
                    if alert.kind in FLIGHT_LIMITS:
                        self.check_conflict(alert)
                    new_frames = self.actions.run(rule.action.type, rule.action.seconds,
                                                  alert.model_copy(update={"alert_id": target.alert_id}), t, patrol)
                    if new_frames:
                        self.verifying[new_frames[0]["mission_id"]] = target
                        self.perceive([f["description"] for f in new_frames])
                        for nf in new_frames:
                            order += 1
                            heapq.heappush(queue, (sec_of_iso(nf["ts"]), order, nf))
                        hold = (sec_of_iso(new_frames[0]["ts"]), sec_of_iso(new_frames[-1]["ts"]) + 5)
            self.check_verification(obs, mission)
            if self.use_reasoner and self.event_triggers:
                for trigger, entity_ids in self.triggers(obs, new_events):
                    known = {o.frame_id for o in self.observations}
                    new = self.reasoner.focused(trigger, entity_ids, obs.ts, obs.sec, self.builder.events,
                                                self.alerts, known)
                    for a in new:
                        self.say(f"  ALERT {a.severity:9s} [llm now {a.confidence:.2f}] {a.message}")
                    self.alerts.extend(new)

        if patrol:
            self.end_mission(patrol, patrol_start, last_obs, patrol_events_from, patrol_alerts_from, patrol_logs_from)
        digest = day_digest(self.day["date"], self.mission_summaries, self.alerts, self.mem.snapshot()) \
            if self.use_reasoner else {"digest": "", "one_sentence": "", "model": "skipped"}
        self.elapsed = time.time() - t0
        return self.save(digest)

    # ---- one incident, one alert ---------------------------------------------------------------
    def escalation_target(self, alert: Alert, rule) -> Alert | None:
        """An open alert this one escalates: same entity, a kind the rule lists, raised in the last 30 min."""
        if not rule.escalates or not alert.entity_ids:
            return None
        return next((a for a in reversed(self.alerts) if a.kind in rule.escalates and alert.sec - a.sec < 1800
                     and set(a.entity_ids) & set(alert.entity_ids)), None)

    def escalate(self, target: Alert, alert: Alert, rule):
        if SEVERITY_RANK[alert.severity] > SEVERITY_RANK[target.severity]:
            target.severity = alert.severity
        target.message, target.recommendation = alert.message, alert.recommendation
        target.evidence_frame_ids = list(dict.fromkeys(target.evidence_frame_ids + alert.evidence_frame_ids))
        target.thread.append(step(alert, "escalated", f"Escalated to {alert.severity}: {alert.message}", rule.id))
        self.say(f"  ESCALATE {target.alert_id} -> {alert.severity} {alert.message}")
        self.maybe_police(target, alert.ts, alert.sec)

    def check_verification(self, obs: Observation, mission: str):
        target = self.verifying.get(mission)
        if not target or any(s["step"] == "verified" for s in target.thread):
            return
        seen = set(self.builder.frame_entities.get(obs.frame_id) or []) & set(target.entity_ids)
        if seen:
            target.evidence_frame_ids.append(obs.frame_id)
            target.thread.append({"ts": obs.ts, "sec": obs.sec, "step": "verified", "kind": target.kind,
                                  "severity": target.severity, "by": mission,
                                  "text": f"Verification flight {mission} confirms the person is still there, {hhmm(obs.sec)}.",
                                  "frame_id": obs.frame_id})
            self.maybe_police(target, obs.ts, obs.sec)

    def maybe_police(self, target: Alert, ts: str, sec: int):
        steps = {s["step"] for s in target.thread}
        if target.severity == "CRITICAL" and "verified" in steps and "recommend" not in steps:
            target.recommendation = ("Person confirmed on site after the verification flight and loitering: call the "
                                     "police and send the on-call guard; keep the drone on the person.")
            target.thread.append({"ts": ts, "sec": sec, "step": "recommend", "kind": target.kind,
                                  "severity": target.severity, "by": "escalation policy",
                                  "text": target.recommendation})

    def check_conflict(self, flight: Alert):
        emergency = next((a for a in reversed(self.alerts) if a.severity == "EMERGENCY" and flight.sec - a.sec < 1800
                          and not any(s["step"] == "conflict" for s in a.thread)), None)
        if not emergency:
            return
        if self.use_reasoner:
            res = self.reasoner.conflict(emergency, flight, flight.sec)
        else:
            res = {"decision": "Return to dock: flight-safety limits are not overridden.",
                   "recommendation": "Rely on fixed cameras and the fire service; ask a resident to check from a safe place.",
                   "reasoning": "Reasoner off; default policy.", "by": "default policy"}
        flight.linked_to = emergency.alert_id
        emergency.thread.append({"ts": flight.ts, "sec": flight.sec, "step": "conflict", "kind": emergency.kind,
                                 "severity": emergency.severity, "by": res["by"], "linked_alert": flight.alert_id,
                                 "text": f"{res['decision']} {res['recommendation']}", "reasoning": res["reasoning"]})
        self.say(f"  CONFLICT {emergency.alert_id} vs {flight.alert_id}: {res['decision']}")

    # ---- event triggers for the reasoner -------------------------------------------------------
    def triggers(self, obs: Observation, events) -> list[tuple[str, list[str]]]:
        out = []
        mem = self.mem

        def unknown(eid):
            e = mem.entities.get(eid or "")
            return e is not None and not e.known and not e.expected

        def fire(key, text, ids):
            if key not in self.triggered:
                self.triggered.add(key)
                out.append((text, ids))

        for ev in events:
            carrier = ev.details.get("carrier")
            if ev.type in ("CARRIED", "OBJECT_REMOVED") and unknown(carrier):
                fire(("parcel", ev.entity_id), f"{mem.display_name(mem.entities[ev.entity_id])} picked up by "
                     f"{mem.display_name(mem.entities[carrier]).lower()} ({carrier}) at {ev.zone}, {hhmm(ev.sec)}",
                     [ev.entity_id, carrier])
        for eid in set(self.builder.frame_entities.get(obs.frame_id) or []):
            if not unknown(eid):
                continue
            ent = mem.entities[eid]
            name = mem.display_name(ent)
            if obs.zone == "street" and ent.kind in ("vehicle", "person"):
                n = len(street_passes(mem, eid))
                if n >= 2 and n > self.passes_seen.get(eid, 1):
                    self.passes_seen[eid] = n
                    fire(("pass", eid, n), f"Unknown {name.lower()} ({eid}) passing the house again: street pass {n}, "
                         f"{hhmm(obs.sec)}", [eid])
            sides = {z for z in ent.zones_visited if z.startswith("perimeter")}
            if ent.kind == "person" and len(sides) >= 2:
                fire(("probe", eid), f"Unknown {name.lower()} ({eid}) seen at {len(sides)} sides of the perimeter "
                     f"({', '.join(sorted(sides))}), {hhmm(obs.sec)}", [eid])
            if ent.kind == "person" and obs.zone == "main_gate":
                cars = [e for e in mem.entities.values() if e.kind == "vehicle" and e.entries
                        and 0 <= obs.sec - sec_of_iso(e.entries[-1]) <= 120]
                if cars:
                    fire(("tailgate", eid), f"Unknown {name.lower()} ({eid}) on foot at the gate right after "
                         f"{mem.display_name(cars[-1]).lower()} ({cars[-1].entity_id}) drove in, {hhmm(obs.sec)}",
                         [eid, cars[-1].entity_id])
            # Back at a place they were before, 10+ min after the last sighting, with an alert already on them.
            # (A different place after a gap is the probing pattern above, not a return.)
            track = mem.track.get(eid, [])
            seen = [sec for sec, *_ in track]
            earlier_alert = any(eid in a.entity_ids for a in self.alerts)
            same_place = obs.zone in {z for _, z, *_ in track[:-1]}
            if ent.kind == "person" and earlier_alert and same_place and len(seen) >= 2 and seen[-1] - seen[-2] >= 600:
                fire(("return", eid, seen[-1] // 600), f"Unknown {name.lower()} ({eid}) is back after {round((seen[-1] - seen[-2]) / 60)} "
                     f"min away, and already had an alert today, {hhmm(obs.sec)}", [eid])
            parcels = [p for p in mem.entities.values() if p.label == "package" and p.on_site]
            if ent.kind == "person" and obs.zone == "front_porch" and parcels:
                fire(("porch", eid), f"Unknown {name.lower()} ({eid}) at the front porch while a parcel is there, "
                     f"{hhmm(obs.sec)}", [eid, *(p.entity_id for p in parcels)])
        return out

    def end_mission(self, mission_id, start_sec, last_obs, ev_from, al_from, log_from):
        events = self.builder.events[ev_from:]
        logs = self.builder.logs[log_from:]
        mission_alerts = self.alerts[al_from:]
        summary = ""
        if self.use_reasoner:
            earlier = [f"{m['mission_id']} {m['from']}-{m['to']}: {m['text']}" for m in self.mission_summaries]
            known = {o.frame_id for o in self.observations}
            summary, new_alerts = self.reasoner.run(mission_id, last_obs.ts, last_obs.sec, events, self.alerts,
                                                    earlier, known)
            for a in new_alerts:
                self.say(f"  ALERT {a.severity:9s} [llm {a.confidence:.2f}] {a.message}")
            self.alerts.extend(new_alerts)
            mission_alerts = mission_alerts + new_alerts
        self.mission_summaries.append({
            "level": "mission", "mission_id": mission_id, "from": hhmm(start_sec), "to": hhmm(last_obs.sec),
            "text": summary or fallback_mission_summary(mission_id, logs, mission_alerts),
            "by": "llm" if summary else "fallback", "alert_ids": [a.alert_id for a in mission_alerts]})
        self.say(f"[{mission_id} {hhmm(start_sec)}-{hhmm(last_obs.sec)}] {len(events)} events, "
                 f"{len(mission_alerts)} alerts")

    def save(self, digest: dict) -> dict:
        out = ROOT / "data" / "processed" / self.out_name
        if self.write:
            out.mkdir(parents=True, exist_ok=True)
        parsed_by = {}
        for o in self.observations:
            parsed_by[o.perceived_by] = parsed_by.get(o.perceived_by, 0) + 1
        result = {
            "frames": self.frame_rows,
            "observations": [o.model_dump() | {"entity_ids": self.builder.frame_entities.get(o.frame_id, [])}
                             for o in self.observations],
            "entities": self.mem.snapshot(),
            "events": [e.model_dump() for e in self.builder.events],
            "alerts": [a.model_dump() for a in sorted(self.alerts, key=lambda a: a.sec)],
            "logs": [l.model_dump() for l in self.builder.final_logs()],
            "actions": self.actions.log,
            "decisions": self.engine.decisions,
            "summaries": {"windows": window_summaries(self.builder.logs), "missions": self.mission_summaries,
                          "day": digest},
            "reasoner_trace": self.reasoner.trace,
            "meta": {"scenario": self.name, "date": self.day["date"], "frames_in": len(self.frames),
                     "frames_processed": len(self.observations), "verification_frames":
                     sum(1 for f in self.frame_rows if f["mission_id"].startswith("V")),
                     "patrol_frames_paused": self.skipped_for_verification, "use_llm": self.use_llm,
                     "use_reasoner": self.use_reasoner, "perceived_by": parsed_by,
                     "elapsed_s": round(self.elapsed, 1),
                     "reasoner_calls": len(self.reasoner.trace),
                     "reasoner_prompt_chars": sum(int(t.get("prompt_chars") or 0) for t in self.reasoner.trace),
                     "reasoner_models": sorted({t["model"] for t in self.reasoner.trace if t.get("model")})},
        }
        if self.write:
            for key, value in result.items():
                (out / f"{key}.json").write_text(json.dumps(value, indent=1))
        return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("--rules-only", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--patrol-end-only", action="store_true", help="ablation: no event-triggered reasoner calls")
    ap.add_argument("--model", help="pin the reasoner to one model for the whole run (no fallback)")
    ap.add_argument("--out", help="write to data/processed/<out> instead of the day's folder (for ablations)")
    args = ap.parse_args()
    run = DayRun(args.day, use_llm=not args.no_llm, use_reasoner=not args.rules_only and not args.no_llm,
                 reasoner_chain=[args.model] if args.model else "strong", event_triggers=not args.patrol_end_only, out_name=args.out)
    res = run.run()
    print("\nLOG (first 25)")
    for l in res["logs"][:25]:
        print("  " + l["text"])
    print("\nALERTS")
    for a in res["alerts"]:
        print(f"  {a['alert_id']} {a['severity']:9s} {a['source']:4s} {a['message']}")
    print("\nDAY:", res["summaries"]["day"].get("one_sentence"))
    print("meta:", res["meta"])


if __name__ == "__main__":
    main()
