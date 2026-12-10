"""Scenario tests named after the brief. They run the full pipeline over the scripted days."""
import re

import pytest

from tests.conftest import alerts_of, entity_named, reasoner_ran


def test_truck_logged_correctly(day1):
    texts = [l["text"] for l in day1["logs"]]
    assert "Blue Ford F150 entered through the main gate, 08:13." in texts
    assert any(re.fullmatch(r"Blue Ford F150 spotted at garage, 1[12]:\d\d\.", t) for t in texts)


def test_alert_raised_at_midnight(day1):
    first = alerts_of(day1, "after_hours_person")
    loiter = alerts_of(day1, "loitering")
    assert first and first[0]["sec"] < 120
    assert loiter and loiter[0]["severity"] == "CRITICAL" and loiter[0]["sec"] < 7 * 60
    # v4: the latch frames make "Attempted entry" the headline; loitering is a step on the same incident.
    said = [loiter[0]["message"]] + [s["text"] for s in loiter[0]["thread"] if s.get("kind") == "loitering"]
    assert any(re.search(r"Person loitering at main gate, 00:0\d\.$", t) for t in said)


def test_verification_flight_confirms_loiterer(day1):
    verify = [a for a in day1["actions"] if a["type"] == "verify"]
    assert verify and verify[0]["zone"] == "main_gate"
    loiter = alerts_of(day1, "loitering")[0]
    assert any("-V01-" in f for f in loiter["evidence_frame_ids"]), "loitering must be confirmed by the hover frames"


def test_f150_entered_twice(day1):
    f150 = entity_named(day1, "blue", "f150")
    assert f150 and len(f150["entries"]) == 2 and len(f150["exits"]) == 1


def test_resident_tesla_logged_not_alerted(day1):
    tesla = entity_named(day1, "tesla")
    assert tesla["known_as"] == "Resident car"
    assert not any(tesla["entity_id"] in a["entity_ids"] for a in day1["alerts"])


def test_animal_does_not_alert(day1):
    deer = entity_named(day1, "deer")
    assert deer and not any(deer["entity_id"] in a["entity_ids"] for a in day1["alerts"])
    assert any(d["entity_id"] == deer["entity_id"] and d["decision"] == "suppressed" for d in day1["decisions"])


def test_expected_visitor_not_alerted(day1):
    worker = entity_named(day1, "blue uniform")
    assert worker["expected"]
    assert not any(worker["entity_id"] in a["entity_ids"] for a in day1["alerts"])


def test_low_battery_triggers_rth(day1):
    battery = alerts_of(day1, "low_battery")
    assert battery and "returning to dock" in battery[0]["message"]
    after = [f for f in day1["frames"] if f["mission_id"] == "P06" and f["sec"] > battery[0]["sec"]]
    assert after and after[0]["telemetry"]["phase"] in ("RTH", "LANDING")


def test_smoke_raises_emergency(day1):
    smoke = alerts_of(day1, "smoke_fire")
    assert smoke and smoke[0]["severity"] == "EMERGENCY" and smoke[0]["zone"] == "garage"


def test_low_visibility_requests_rescan(day1):
    low = alerts_of(day1, "low_visibility")
    assert low
    rescans = [a for a in day1["actions"] if a["type"] == "rescan"]
    assert rescans and rescans[0]["zone"] == "perimeter_fence_north"
    spotlight = [f for f in day1["frames"] if f["mission_id"] == rescans[0]["mission_id"]]
    assert any("deer" in f["description"].lower() for f in spotlight), "the re-scan should reveal the deer"


def test_flight_safety_alerts(day1):
    for kind in ("gps_loss", "geofence_breach", "high_wind"):
        assert alerts_of(day1, kind), kind


def test_package_theft_detected_by_reasoner(day1, day1_rules_only):
    if not reasoner_ran(day1):
        pytest.skip("no cached reasoner output")
    assert not alerts_of(day1_rules_only, "package_theft"), "rules alone should not catch this"
    theft = alerts_of(day1, "package_theft")
    assert theft and theft[0]["source"] == "llm" and theft[0]["evidence_frame_ids"]


def test_casing_detected_by_reasoner(day1):
    if not reasoner_ran(day1):
        pytest.skip("no cached reasoner output")
    assert alerts_of(day1, "casing")


def test_resident_package_pickup_is_not_theft(day2):
    if not reasoner_ran(day2):
        pytest.skip("no cached reasoner output")
    assert not alerts_of(day2, "package_theft")


def test_day2_intrusion_and_gate(day2):
    assert alerts_of(day2, "intrusion")[0]["severity"] == "CRITICAL"
    assert alerts_of(day2, "gate_open_after_hours")


def test_no_alert_cites_missing_frames(day1):
    frame_ids = {f["frame_id"] for f in day1["frames"]}
    for a in day1["alerts"]:
        assert set(a["evidence_frame_ids"]) <= frame_ids, a["alert_id"]
