"""Print a scripted day as a readable timeline, skipping the empty frames.

    python -m backend.sim.show_day day1 [--all]
"""
import argparse
import json

from backend.core.clock import sec_of_iso
from backend.core.site import zone_at
from backend.sim.flight import describe_telemetry, look_distance
from backend.sim.generate_day import OUT_DIR
import math


def camera_zone(t: dict) -> str:
    if t["x_m"] is None:
        return "unknown (no GPS)"
    d = look_distance(t["alt_m"], t["gimbal_pitch_deg"])
    h = math.radians(t["heading_deg"])
    return zone_at(t["x_m"] + d * math.sin(h), t["y_m"] + d * math.cos(h))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("--all", action="store_true", help="include empty frames")
    args = ap.parse_args()
    truth = json.loads((OUT_DIR / f"{args.day}.truth.json").read_text())
    last_mission = None
    for line in open(OUT_DIR / f"{args.day}.jsonl"):
        fr = json.loads(line)
        t = fr["telemetry"]
        if fr["mission_id"] != last_mission:
            m = next(m for m in truth["missions"] if m["id"] == fr["mission_id"])
            print(f"\n== {m['id']}  {m['start']}-{m['end']}  ({m['frames']} frames)")
            last_mission = fr["mission_id"]
        busy = truth["frames"][fr["frame_id"]]["objects"]
        flags = [f"batt {t['battery_pct']}%" if t["battery_pct"] < 30 else "",
                 f"wind {t['wind_mps']}" if t["wind_mps"] > 8 else "", "" if t["gps_ok"] else "NO GPS",
                 t["phase"] if t["phase"] not in ("PATROL",) else ""]
        flags = " ".join(f for f in flags if f)
        if args.all or busy or flags.strip() not in ("", "TAKEOFF", "LANDING"):
            print(f"{fr['frame_id']}  {describe_telemetry(t, sec_of_iso(fr['ts']), camera_zone(t)):42s} "
                  f"{fr['description'][:95]}  {flags}")


if __name__ == "__main__":
    main()
