"""Closing the loop: alerts lead to drone actions, and those actions produce new frames.

verify  - divert the drone to the zone and hold over it; the patrol pauses meanwhile
rescan  - same, for 30 s, with the spotlight on (dark or unclear frames)
notify  - simulated message to the owner / on-call guard, recorded in the action log

The new frames come from the same scripted world as the patrol, so what the drone sees on a
verification flight is whatever is really there at that moment. Nothing is pre-decided.
"""
import random

from backend.core.clock import hhmm
from backend.core.schemas import Alert
from backend.core.site import zone_name
from backend.sim.flight import hover_frames


class Actions:
    def __init__(self, day: dict, seed: int):
        self.day = day
        self.rng = random.Random(seed + 1000)
        self.log: list[dict] = []
        self.verify_count = 0
        self.busy_until = -1  # the drone can only be in one place

    def run(self, action_type: str, seconds: int, alert: Alert, telemetry: dict, patrol_mission: str) -> list[dict]:
        """Returns new frames to inject into the stream (possibly none)."""
        zone = alert.zone
        if action_type == "notify":
            self.log.append({"ts": alert.ts, "type": "notify", "alert_id": alert.alert_id,
                             "text": f"Notified owner and on-call guard: {alert.message}"})
            return []
        if action_type not in ("verify", "rescan") or not zone or alert.sec < self.busy_until:
            return []
        self.verify_count += 1
        mission_id = f"V{self.verify_count:02d}"
        start = alert.sec + 10
        frames = hover_frames(self.day, mission_id, zone, start, seconds, telemetry["battery_pct"],
                              telemetry["wind_mps"], self.rng, spotlight=(action_type == "rescan"))
        self.busy_until = start + seconds
        for i, (frame, _truth) in enumerate(frames):
            frame["frame_id"] = f"{self.day['name']}-{mission_id}-{i + 1:03d}"
            frame["telemetry"]["parent_mission"] = patrol_mission
        verb = "Re-scan with spotlight" if action_type == "rescan" else "Verification hover"
        self.log.append({"ts": alert.ts, "type": action_type, "alert_id": alert.alert_id, "mission_id": mission_id,
                         "zone": zone, "frames": len(frames),
                         "text": f"{verb} over the {zone_name(zone)} from {hhmm(start)} for {seconds}s ({mission_id})"})
        return [f for f, _ in frames]
