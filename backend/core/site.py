"""Site geometry: zones as polygons on a local metre grid."""
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE_PATH = ROOT / "data" / "site.json"


@lru_cache
def load_site() -> dict:
    return json.loads(SITE_PATH.read_text())


def point_in_polygon(x: float, y: float, poly: list) -> bool:
    # Ray casting: count how many polygon edges a ray going right from (x, y) crosses.
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside
    return inside


def zone_at(x: float, y: float) -> str:
    """First zone containing the point. Zone order in site.json decides overlaps (gate wins over fence)."""
    for zone in load_site()["zones"]:
        if any(point_in_polygon(x, y, p) for p in zone["polygons"]):
            return zone["id"]
    return "grounds"


def zone_centroid(zone_id: str) -> tuple[float, float]:
    zone = next(z for z in load_site()["zones"] if z["id"] == zone_id)
    pts = zone["polygons"][0]
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def zone_name(zone_id: str) -> str:
    for zone in load_site()["zones"]:
        if zone["id"] == zone_id:
            return zone["name"]
    return zone_id.replace("_", " ")


ON_ZONES = {"street", "driveway", "front_lawn", "front_porch"}
IN_ZONES = {"backyard"}


def at_zone(zone_id: str) -> str:
    """The brief's log style is "spotted at garage" (no article); only the preposition changes:
    "on street", "in backyard"."""
    prep = "on" if zone_id in ON_ZONES else "in" if zone_id in IN_ZONES else "at"
    return f"{prep} {zone_name(zone_id)}"


def inside_geofence(x: float, y: float) -> bool:
    return point_in_polygon(x, y, load_site()["geofence"])
