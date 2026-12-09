"""Unit tests: geometry, perception parser, re-identification, allowlist, rules."""
import random

import pytest

from backend.core.clock import in_window, to_sec
from backend.core.events import EventBuilder
from backend.core.fusion import flight_flags, frame_zone
from backend.core.memory import Memory, clothing_match
from backend.core.perception import regex_parse
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import Event, ObjectObs, Observation
from backend.core.site import load_site, zone_at
from backend.sim.flight import GIMBAL_PITCH_DEG, PATROL_ALT_M, pose_for


def obs(label, kind, **kw):
    return ObjectObs(label=label, kind=kind, **kw)


# ---- geometry and fusion ----------------------------------------------------------------------

def test_zone_lookup_points():
    assert zone_at(56, 15) == "main_gate"      # gate wins over the south fence it sits in
    assert zone_at(10, 14) == "perimeter_fence_south"
    assert zone_at(90, 67) == "pool"
    assert zone_at(500, 500) == "grounds"


@pytest.mark.parametrize("zone", [z["id"] for z in load_site()["zones"]])
def test_camera_footprint_lands_in_target_zone(zone):
    """The drone is placed 17 m behind the zone; projecting the camera ray must land back inside it."""
    x, y, h = pose_for(zone, random.Random(1))
    t = {"x_m": x, "y_m": y, "alt_m": PATROL_ALT_M, "heading_deg": h, "gimbal_pitch_deg": GIMBAL_PITCH_DEG, "gps_ok": True}
    assert frame_zone(t) == zone


def test_no_gps_means_unknown_zone():
    assert frame_zone({"x_m": None, "y_m": None, "alt_m": 30, "heading_deg": 0, "gimbal_pitch_deg": -60,
                       "gps_ok": False}) == "unknown"


def test_flight_flags():
    t = {"battery_pct": 22, "wind_mps": 11, "gps_ok": True, "x_m": 130, "y_m": 50, "phase": "PATROL"}
    assert flight_flags(t) == {"BATTERY_LOW": True, "WIND_HIGH": True, "GPS_LOST": False, "GEOFENCE_BREACH": True}


def test_time_window_wraps_midnight():
    assert in_window(to_sec("23:30"), "22:00", "06:00")
    assert in_window(to_sec("00:01"), "22:00", "06:00")
    assert not in_window(to_sec("12:00"), "22:00", "06:00")


# ---- regex perception (fallback path) ------------------------------------------------------------

def test_regex_parses_paraphrased_f150():
    for text in ["Blue Ford F-150 pickup driving in through the main gate.", "A blue F150 rolling through the gate.",
                 "Blue pickup truck entering at the gate."]:
        o = regex_parse("x", text).objects[0]
        assert o.label == "pickup truck" and o.color == "blue" and o.action == "entering"


def test_regex_person_walking_to_car_is_a_person():
    objs = regex_parse("x", "A woman in a red jacket walking to the car.").objects
    assert [o.kind for o in objs] == ["person"] and objs[0].clothing == "red jacket"


def test_regex_flags_poor_visibility():
    r = regex_parse("x", "Very dark, grainy IR frame. A shape that might be a person or an animal near the fence.")
    assert r.visibility == "poor" and r.objects[0].confidence < 0.5


# ---- memory: re-identification and allowlist ------------------------------------------------------

def test_reid_matches_f150_with_fewer_details():
    m = Memory()
    a, new_a = m.resolve(obs("pickup truck", "vehicle", color="blue", make="Ford", model="F150"), "main_gate",
                         "2026-12-08T08:13:00", "f1", set())
    b, new_b = m.resolve(obs("pickup truck", "vehicle", color="blue"), "garage", "2026-12-08T17:40:00", "f2", set())
    assert new_a and not new_b and a.entity_id == b.entity_id


def test_reid_rejects_different_colour():
    m = Memory()
    a, _ = m.resolve(obs("car", "vehicle", color="white", make="Tesla"), "driveway", "2026-12-08T08:00:00", "f1", set())
    b, new = m.resolve(obs("car", "vehicle", color="grey"), "street", "2026-12-08T15:00:00", "f2", set())
    assert new and a.entity_id != b.entity_id


def test_grey_jacket_is_not_the_resident_in_red_jacket():
    """Regression: 'jacket' alone once made a stranger match the resident."""
    assert not clothing_match("grey jacket", "red jacket")
    m = Memory()
    anita, _ = m.resolve(obs("person", "person", clothing="red jacket"), "driveway", "2026-12-08T08:14:00", "f1", set())
    thief, new = m.resolve(obs("person", "person", clothing="grey jacket"), "front_porch", "2026-12-08T15:21:00", "f2", set())
    assert anita.known and new and not thief.known


def test_allowlist_by_plate_and_by_looks():
    m = Memory()
    e, _ = m.resolve(obs("car", "vehicle", plate="MH12 RK 4471"), "driveway", "2026-12-08T00:00:00", "f1", set())
    assert e.known_as == "Resident car"
    m2 = Memory()
    e2, _ = m2.resolve(obs("car", "vehicle", color="white", make="Tesla"), "driveway", "2026-12-08T00:00:00", "f1", set())
    assert e2.known


def test_expected_visitor_only_inside_time_window():
    m = Memory()
    e, _ = m.resolve(obs("person", "person", clothing="blue uniform"), "pool", "2026-12-08T11:30:00", "f1", set())
    assert e.expected
    m2 = Memory()
    e2, _ = m2.resolve(obs("person", "person", clothing="blue uniform"), "pool", "2026-12-08T15:30:00", "f1", set())
    assert not e2.expected


# ---- rules ---------------------------------------------------------------------------------------

def make_observation(t, zone, objects, fid="f"):
    return Observation(frame_id=fid, ts=f"2026-12-08T{t}", sec=to_sec(t), mission_id="P01", zone=zone, objects=objects,
                       lighting="night", visibility="good", raw_description="")


def feed(frames):
    """frames: list of (time, zone, objects). Returns alerts and the engine."""
    mem = Memory()
    eb = EventBuilder(mem)
    engine = RuleEngine(load_rules(), mem)
    tel = {"battery_pct": 90, "wind_mps": 3, "gps_ok": True, "x_m": 60, "y_m": 40, "phase": "PATROL"}
    alerts = []
    for i, (t, zone, objs) in enumerate(frames):
        for ev in eb.process(make_observation(t, zone, objs, f"f{i}"), tel):
            alerts += [a for a, _ in engine.evaluate(ev)]
    return alerts, engine


def test_person_at_gate_after_hours_then_loitering():
    hood = obs("person", "person", clothing="dark hoodie", action="standing")
    alerts, _ = feed([(f"00:0{m}:00", "main_gate", [hood]) for m in range(5)])
    assert [a.kind for a in alerts] == ["after_hours_person", "loitering"]
    assert alerts[1].message == "Person loitering at main gate, 00:03."


def test_cooldown_stops_repeat_alerts():
    hood = obs("person", "person", clothing="dark hoodie")
    alerts, _ = feed([("00:00:00", "main_gate", [hood]), ("00:05:00", "street", [hood]),
                      ("00:06:00", "main_gate", [hood])])
    assert sum(a.kind == "after_hours_person" for a in alerts) == 1


def test_resident_at_night_is_suppressed_not_alerted():
    anita = obs("person", "person", clothing="red jacket")
    alerts, engine = feed([("23:30:00", "backyard", [anita])])
    assert alerts == [] and engine.decisions[0]["reason"].startswith("allowlisted")


def test_animal_is_suppressed():
    alerts, engine = feed([("21:43:00", "backyard", [obs("deer", "animal", color="brown")])])
    assert alerts == [] and engine.decisions and engine.decisions[0]["reason"].startswith("S01")


def test_intrusion_in_restricted_zone():
    alerts, _ = feed([("02:03:00", "perimeter_fence_west", [obs("person", "person", clothing="black clothes")])])
    assert alerts[0].kind == "intrusion" and alerts[0].severity == "CRITICAL"


def test_gate_open_only_after_hours():
    gate = obs("gate", "object", state="open")
    day_alerts, _ = feed([("17:40:00", "main_gate", [gate])])
    night_alerts, _ = feed([("22:10:00", "main_gate", [gate])])
    assert day_alerts == [] and night_alerts[0].kind == "gate_open_after_hours"


def test_smoke_is_emergency():
    alerts, _ = feed([("22:18:00", "garage", [obs("smoke", "hazard", color="grey")])])
    assert alerts[0].severity == "EMERGENCY" and alerts[0].message == "Smoke near the garage, 22:18."


def test_flight_rules_are_edge_triggered():
    mem = Memory()
    eb, engine = EventBuilder(mem), RuleEngine(load_rules(), mem)
    alerts = []
    for i, batt in enumerate([30, 26, 24.5, 24.2, 23.9]):
        t = {"battery_pct": batt, "wind_mps": 3, "gps_ok": True, "x_m": 60, "y_m": 40, "phase": "PATROL"}
        for ev in eb.process(make_observation(f"15:2{i}:00", "garage", []), t):
            alerts += [a for a, _ in engine.evaluate(ev)]
    assert [a.kind for a in alerts] == ["low_battery"]


def test_first_sighting_moving_through_gate_counts_as_entry():
    # Regression: the LLM described the morning F150 as "moving" through the gate, so its first
    # arrival was not counted and "entered twice" came out as once.
    truck = dict(color="blue", make="Ford", model="F150", label="pickup truck")
    _, engine = feed([
        ("08:13:40", "main_gate", [obs(kind="vehicle", action="moving", **truck)]),
        ("12:04:40", "main_gate", [obs(kind="vehicle", action="leaving", **truck)]),
        ("17:38:45", "main_gate", [obs(kind="vehicle", action="entering", **truck)]),
        ("17:39:00", "main_gate", [obs(kind="vehicle", action="moving", **truck)]),
    ])
    (f150,) = [e for e in engine.mem.entities.values() if e.kind == "vehicle"]
    assert len(f150.entries) == 2 and len(f150.exits) == 1


def test_scenery_is_not_tracked(monkeypatch):
    # Regression: "Backyard clear, furniture in place." became a tracked object and the reasoner
    # reported "New furniture detected in backyard".
    from backend.core import perception
    from backend.core.schemas import FrameReading, PerceptionBatch

    class FakeLLM:
        def complete_json(self, *a, **k):
            return PerceptionBatch(frames=[FrameReading(frame_id="t0", objects=[obs("furniture", "object")])]), "fake", {}

    monkeypatch.setattr(perception, "get_llm", lambda: FakeLLM())
    readings, _ = perception.llm_parse_batch([("t0", "Backyard clear, furniture in place.")])
    assert readings[0].objects == []


def test_made_up_citations_are_removed():
    # Regression: the agent once wrote ids built from times ([day1-08:14]) that the old pattern missed.
    from backend.agent.agent import check_citations
    text, cited, bad = check_citations("day1", "Entered at 08:13 [day1-00128]. Also seen [day1-08:14].")
    assert [c["frame_id"] for c in cited] == ["day1-00128"]
    assert bad == ["day1-08:14"] and "08:14]" not in text


def test_street_passes_merge_back_to_back_laps():
    from backend.core.memory import Memory
    from backend.core.reasoner import street_passes
    mem = Memory()
    # Seen at 15:07, then twice within one pass (15:24 and 15:27), then at 15:48: three passes, not four.
    mem.track["V-005"] = [(s, "street", "moving", f"f{s}") for s in (54420, 55440, 55620, 56880)]
    assert len(street_passes(mem, "V-005")) == 3
