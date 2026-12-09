"""Telemetry fusion: where is the camera looking, and is the flight itself safe?

Zone: project the camera centre onto the ground (altitude + gimbal pitch + heading), then do a
point-in-polygon test against the site zones. Without GPS we cannot place the frame, so the zone is
"unknown" and the frame is still kept and searchable by text.
"""
import math

from backend.core.site import inside_geofence, zone_at

LOW_BATTERY_PCT = 25.0
HIGH_WIND_MPS = 10.0


def camera_point(t: dict) -> tuple[float, float] | None:
    if not t.get("gps_ok", True) or t.get("x_m") is None:
        return None
    pitch = t.get("gimbal_pitch_deg", -90)
    ahead = 0.0 if pitch <= -89.9 else t["alt_m"] / math.tan(math.radians(-pitch))
    h = math.radians(t.get("heading_deg", 0))
    return t["x_m"] + ahead * math.sin(h), t["y_m"] + ahead * math.cos(h)


def frame_zone(t: dict) -> str:
    p = camera_point(t)
    return "unknown" if p is None else zone_at(*p)


def flight_flags(t: dict) -> dict[str, bool]:
    """Current state of each flight-safety condition. The event layer turns changes into events."""
    return {
        "BATTERY_LOW": t["battery_pct"] < LOW_BATTERY_PCT and t["phase"] != "DOCKED",
        "WIND_HIGH": t["wind_mps"] > HIGH_WIND_MPS,
        "GPS_LOST": not t["gps_ok"],
        "GEOFENCE_BREACH": t["x_m"] is not None and not inside_geofence(t["x_m"], t["y_m"]),
    }
