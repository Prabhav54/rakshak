"""Generate a scripted day of patrol frames + telemetry, and the ground-truth file.

    python -m backend.sim.generate_day day1
    python -m backend.sim.generate_day --all

Writes data/scenarios/<day>.jsonl (what the pipeline sees) and <day>.truth.json (what actually
happened, used only by tests and the evaluator). Seeded, so reruns are identical.
"""
import argparse
import json
import random
from pathlib import Path

from backend.core.clock import to_sec, hhmmss
from backend.core.fusion import frame_zone
from backend.core.site import load_site
from backend.sim import scenarios
from backend.sim.flight import (DRAIN_PER_FRAME, FRAME_EVERY_S, GIMBAL_PITCH_DEG, PATROL_ALT_M, PATROL_ROUTE,
                                make_frame, pose_for, telemetry)

OUT_DIR = Path(__file__).resolve().parents[2] / "data" / "scenarios"
LOW_BATTERY_RTH = 25.0
MAX_WIND_MPS = 10.0


def in_any(sec: int, windows) -> bool:
    return any(to_sec(a) <= sec < to_sec(b) for a, b in windows or [])


def wind_at(sec: int, mission: dict, rng: random.Random) -> float:
    base = 3.0 + rng.uniform(-0.8, 0.8)
    ramp = mission.get("wind_ramp")
    if not ramp:
        return base
    a, b, peak = to_sec(ramp[0]), to_sec(ramp[1]), ramp[2]
    if sec < a:
        return base
    if sec >= b:
        return peak + rng.uniform(-0.3, 0.3)
    return base + (peak - base) * (sec - a) / (b - a)


def fly_mission(day: dict, mission: dict, rng: random.Random) -> list[tuple[dict, dict]]:
    out = []
    dock = load_site()["dock"]
    mid = mission["id"]
    t, end = to_sec(mission["start"]), to_sec(mission["end"])
    battery = float(mission.get("battery", 100))

    def emit(phase, x, y, alt, heading, pitch, zone, wind, gps_ok=True):
        telem = telemetry(mid, phase, x, y, alt, heading, pitch, battery, wind, gps_ok)
        out.append(make_frame(day, t, telem, zone, rng))

    for _ in range(2):
        emit("TAKEOFF", dock["x"], dock["y"], 12, 0, -90, "dock", wind_at(t, mission, rng))
        t += FRAME_EVERY_S

    route_i = 0
    abort = False
    while not abort and t < end - 20:
        zone = PATROL_ROUTE[route_i % len(PATROL_ROUTE)]
        route_i += 1
        x, y, heading = pose_for(zone, rng)
        hover, extended = 3, False
        i = 0
        while i < hover:
            wind = wind_at(t, mission, rng)
            gps_ok = not in_any(t, mission.get("gps_loss"))
            fx, fy, view_zone = x, y, zone
            if in_any(t, mission.get("drift")):
                # A gust pushes the drone outside the boundary; the camera now films wherever it points.
                fx = 123.5
                view_zone = frame_zone({"x_m": fx, "y_m": fy, "alt_m": PATROL_ALT_M, "heading_deg": heading,
                                        "gimbal_pitch_deg": GIMBAL_PITCH_DEG, "gps_ok": True})
            battery -= DRAIN_PER_FRAME
            emit("PATROL", fx, fy, PATROL_ALT_M, heading, GIMBAL_PITCH_DEG, view_zone, wind, gps_ok)
            # Hold a little longer when something is in view, like a real tracking behaviour.
            if out[-1][1]["objects"] and not extended:
                hover, extended = hover + 3, True
            t += FRAME_EVERY_S
            i += 1
            if battery < LOW_BATTERY_RTH or wind > MAX_WIND_MPS or t >= end - 20:
                abort = True
                break

    wind = wind_at(t, mission, rng)
    emit("RTH", dock["x"] - 10, dock["y"] + 5, PATROL_ALT_M, 135.0, -90, "grounds", wind)
    t += FRAME_EVERY_S
    for _ in range(2):
        emit("LANDING", dock["x"], dock["y"], 6, 0, -90, "dock", wind)
        t += FRAME_EVERY_S
    return out


def generate(name: str) -> dict:
    day = scenarios.load(name)
    rng = random.Random(day["seed"])
    frames, truth_frames, missions = [], {}, []
    for mission in day["missions"]:
        flown = fly_mission(day, mission, rng)
        missions.append({"id": mission["id"], "start": mission["start"], "end": flown[-1][0]["ts"][11:16],
                         "frames": len(flown)})
        for frame, truth in flown:
            frame_id = f"{name}-{len(frames) + 1:05d}"
            frames.append({"frame_id": frame_id, **frame})
            truth_frames[frame_id] = truth

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / f"{name}.jsonl", "w") as f:
        for fr in frames:
            f.write(json.dumps(fr) + "\n")
    truth = {
        "scenario": name, "date": day["date"], "missions": missions,
        "expected_alerts": day["truth_alerts"], "must_not_alert": day["must_not_alert"], "facts": day["facts"],
        "entities": [{"id": a.id, "kind": a.kind, "label": a.label, **a.attributes,
                      "segments": [[hhmmss(s.start), hhmmss(s.end), s.zone, s.action] for s in a.segments]}
                     for a in day["world"].actors],
        "frames": truth_frames,
    }
    (OUT_DIR / f"{name}.truth.json").write_text(json.dumps(truth, indent=1))
    return {"frames": len(frames), "missions": missions}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("days", nargs="*", default=[])
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    for name in (list(scenarios.SCENARIOS) if args.all or not args.days else args.days):
        info = generate(name)
        print(f"{name}: {info['frames']} frames, {len(info['missions'])} missions")


if __name__ == "__main__":
    main()
