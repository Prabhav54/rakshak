"""Run a whole day through the agent, frame by frame, in time order.

    python -m backend.core.pipeline day1                 # full run (LLM perception + reasoner)
    python -m backend.core.pipeline day1 --rules-only    # ablation: no reasoner
    python -m backend.core.pipeline day1 --no-llm        # ablation: regex perception, no reasoner

For each frame: fuse telemetry -> zone, perceive objects, update memory, derive events, check rules,
run actions (which may add verification frames to the queue). At the end of each patrol the reasoner
reads the memory and may add pattern alerts. Everything is written to data/processed/<day>/.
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
from backend.core.reasoner import Reasoner
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import Observation
from backend.core.summaries import day_digest, fallback_mission_summary, window_summaries
from backend.sim import scenarios

ROOT = Path(__file__).resolve().parents[2]
SCEN = ROOT / "data" / "scenarios"


def lighting(sec: int) -> str:
    return "night" if sec < 6.5 * 3600 or sec >= 18.5 * 3600 else "day"


class DayRun:
    def __init__(self, name: str, use_llm=True, use_reasoner=True, reasoner_chain="strong",
                 perception_prompt="v1", reasoner_prompt="v1", frames_override=None, verbose=True, write=True):
        self.name = name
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

            for ev in self.builder.process(obs, t):
                for alert, rule in self.engine.evaluate(ev):
                    self.alerts.append(alert)
                    self.say(f"  ALERT {alert.severity:9s} {alert.message}")
                    new_frames = self.actions.run(rule.action.type, rule.action.seconds, alert, t, patrol)
                    if new_frames:
                        self.perceive([f["description"] for f in new_frames])
                        for nf in new_frames:
                            order += 1
                            heapq.heappush(queue, (sec_of_iso(nf["ts"]), order, nf))
                        hold = (sec_of_iso(new_frames[0]["ts"]), sec_of_iso(new_frames[-1]["ts"]) + 5)

        if patrol:
            self.end_mission(patrol, patrol_start, last_obs, patrol_events_from, patrol_alerts_from, patrol_logs_from)
        digest = day_digest(self.day["date"], self.mission_summaries, self.alerts, self.mem.snapshot()) \
            if self.use_reasoner else {"digest": "", "one_sentence": "", "model": "skipped"}
        self.elapsed = time.time() - t0
        return self.save(digest)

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
        out = ROOT / "data" / "processed" / self.name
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
            "logs": [l.model_dump() for l in self.builder.logs],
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
                     "elapsed_s": round(self.elapsed, 1)},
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
    args = ap.parse_args()
    run = DayRun(args.day, use_llm=not args.no_llm, use_reasoner=not args.rules_only and not args.no_llm)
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
