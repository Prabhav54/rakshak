"""Simulated flight: where the drone is, where the camera points, and how the battery and wind behave.

The camera is tilted 60 degrees down, so at 30 m altitude it looks at a point about 17 m ahead of the
drone. To film a zone, we place the drone 17 m "behind" the zone centre along its heading.
"""
import math
import random

from backend.core.clock import iso, hhmm
from backend.core.site import load_site, zone_centroid

PATROL_ALT_M = 30.0
GIMBAL_PITCH_DEG = -60.0
FRAME_EVERY_S = 5
DRAIN_PER_FRAME = 1.6 / 12  # about 1.6 % per minute in flight
PROPERTY_CENTRE = (60.0, 45.0)

PATROL_ROUTE = ["main_gate", "street", "driveway", "garage", "front_porch", "front_lawn",
                "perimeter_fence_west", "backyard", "perimeter_fence_north", "pool",
                "perimeter_fence_east", "perimeter_fence_south"]


def look_distance(alt_m: float, pitch_deg: float) -> float:
    if pitch_deg <= -89.9:
        return 0.0
    return alt_m / math.tan(math.radians(-pitch_deg))


def pose_for(zone: str, rng: random.Random) -> tuple[float, float, float]:
    """Drone x, y and heading that put the camera centre on the zone (with a little jitter)."""
    tx, ty = zone_centroid(zone)
    tx += rng.uniform(-1.5, 1.5)
    ty += rng.uniform(-1.0, 1.0)
    dx, dy = tx - PROPERTY_CENTRE[0], ty - PROPERTY_CENTRE[1]
    heading = math.degrees(math.atan2(dx, dy)) % 360  # 0 = north, 90 = east
    d = look_distance(PATROL_ALT_M, GIMBAL_PITCH_DEG)
    x = tx - d * math.sin(math.radians(heading))
    y = ty - d * math.cos(math.radians(heading))
    return round(x, 1), round(y, 1), round(heading, 1)


def telemetry(mission_id: str, phase: str, x, y, alt, heading, pitch, battery, wind, gps_ok=True) -> dict:
    return {
        "mission_id": mission_id, "phase": phase,
        "x_m": x if gps_ok else None, "y_m": y if gps_ok else None,
        "alt_m": round(alt, 1), "heading_deg": heading, "gimbal_pitch_deg": pitch,
        "battery_pct": round(battery, 1), "wind_mps": round(wind, 1), "gps_ok": gps_ok,
    }


def lighting_prefix(sec: int) -> str:
    hour = sec / 3600
    return "IR night view: " if hour < 6.5 or hour >= 18.5 else ""


def make_frame(day: dict, sec: int, telem: dict, zone: str, rng: random.Random, spotlight: bool = False):
    view = day["world"].view(sec, zone, rng, spotlight=spotlight)
    prefix = "" if spotlight else lighting_prefix(sec)
    text = prefix + view.description if prefix else view.description
    if spotlight:
        text = "Spotlight on: " + text
    frame = {"ts": iso(day["date"], sec), "mission_id": telem["mission_id"], "telemetry": telem, "description": text}
    truth = {"zone": zone, "visibility": view.visibility, "objects": view.objects}
    return frame, truth


def hover_frames(day: dict, mission_id: str, zone: str, start: int, seconds: int, battery: float,
                 wind: float, rng: random.Random, spotlight: bool = False):
    """Frames for an on-demand verification or re-scan: the drone diverts to the zone and holds over it."""
    frames = []
    t = start
    x, y, h = pose_for(zone, rng)
    while t < start + seconds:
        battery -= DRAIN_PER_FRAME
        frames.append(make_frame(day, t, telemetry(mission_id, "HOVER", x, y, PATROL_ALT_M, h, GIMBAL_PITCH_DEG,
                                                   battery, wind), zone, rng, spotlight))
        t += FRAME_EVERY_S
    return frames


def describe_telemetry(telem: dict, sec: int, zone: str) -> str:
    """The brief's telemetry style: 'Time 00:01, location: gate'."""
    return f"Time {hhmm(sec)}, location: {zone.replace('_', ' ')}"
