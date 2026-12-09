"""Regression tests for problems found by clicking through the deployed site."""
import json
import re
from pathlib import Path

import pytest

from backend.agent import tools
from backend.agent.agent import check_citations
from backend.core.clock import to_sec
from tests.conftest import alerts_of, reasoner_ran

TRUTH = Path(__file__).resolve().parents[1] / "data" / "scenarios"


def test_carried_parcel_stays_one_entity(day1_rules_only):
    parcels = [e for e in day1_rules_only["entities"] if e["label"] == "package"]
    assert len(parcels) == 1, "the parcel in the thief's hands is the same parcel, not a new one"
    assert parcels[0]["carried_by"] == "P-005"
    texts = [l["text"] for l in day1_rules_only["logs"]]
    assert not any(t.startswith("Package left at main gate") for t in texts)
    assert any(re.fullmatch(r"Brown package carried by person in grey jacket on front porch, 15:2\d\.", t) for t in texts)


def test_removed_as_soon_as_a_stranger_carries_it(day1_rules_only):
    removed = [e for e in day1_rules_only["events"] if e["type"] == "OBJECT_REMOVED"]
    assert removed and removed[0]["details"]["carrier"] == "P-005"
    assert removed[0]["sec"] < to_sec("15:22")


def test_one_name_per_entity_in_the_log(day1_rules_only):
    tesla = [l["text"] for l in day1_rules_only["logs"] if l["entity_id"] == "V-001"]
    assert tesla and all(t.startswith("White Tesla Model 3 ") for t in tesla)


def test_no_spotted_line_next_to_an_entry(day1_rules_only):
    seen = {}
    for l in day1_rules_only["logs"]:
        seen.setdefault((l["frame_id"], l["entity_id"]), []).append(l["text"])
    assert all(len(v) == 1 for k, v in seen.items() if k[1]), "one line per entity per frame"


def test_log_prepositions(day1_rules_only):
    texts = [l["text"] for l in day1_rules_only["logs"]]
    assert not any("at street" in t or "at driveway" in t for t in texts)
    assert any(" on street, " in t for t in texts)


def test_objects_question_covers_everything():
    inv = tools.list_objects("day1")
    for group in ("vehicles", "people", "animals", "hazards", "items"):
        assert inv["counts"].get(group), f"{group} missing from the inventory"
    names = {x["name"] for g in inv["groups"].values() for x in g}
    assert "Brown deer" in names and "Smoke" in names
    both = tools.list_objects("day1", source="video")
    assert both["real_video_clip"]["counts"]["vehicles"] >= 1


def test_day_answer_may_cite_the_video_clip():
    text, cited, bad = check_citations("day1", "Cars [video_oakpark-0001] and the truck [day1-00128], not [day2-00003].")
    assert {c["frame_id"] for c in cited} == {"video_oakpark-0001", "day1-00128"}
    assert bad == ["day2-00003"]


def test_casing_waits_for_the_third_pass(day1):
    """The eval and this test must agree: casing counts only inside the truth window."""
    if not reasoner_ran(day1):
        pytest.skip("no cached reasoner output")
    truth = next(t for t in json.loads((TRUTH / "day1.truth.json").read_text())["expected_alerts"] if t["kind"] == "casing")
    casing = alerts_of(day1, "casing")
    assert casing, "casing not raised"
    assert casing[0]["sec"] >= to_sec(truth["window"][0]) - 60, "raised before the third pass"


def test_loitering_escalates_one_alert(day1_rules_only):
    gate = [a for a in day1_rules_only["alerts"] if a["kind"] == "after_hours_person"]
    assert len(gate) == 1 and not [a for a in day1_rules_only["alerts"] if a["kind"] == "loitering"]
    steps = [s["step"] for s in gate[0]["thread"]]
    assert steps[0] == "raised" and "escalated" in steps and "verified" in steps and steps[-1] == "recommend"
    assert gate[0]["severity"] == "CRITICAL" and "police" in gate[0]["recommendation"]


def test_wind_abort_is_linked_to_the_smoke_emergency(day1_rules_only):
    smoke = next(a for a in day1_rules_only["alerts"] if a["kind"] == "smoke_fire")
    wind = next(a for a in day1_rules_only["alerts"] if a["kind"] == "high_wind")
    assert wind["linked_to"] == smoke["alert_id"]
    assert any(s["step"] == "conflict" and s["linked_alert"] == wind["alert_id"] for s in smoke["thread"])


def test_eval_counts_an_escalated_alert_for_both_kinds(day1_rules_only):
    from eval.run_eval import score_alerts
    truth = json.loads((TRUTH / "day1.truth.json").read_text())["expected_alerts"]
    found = {d["kind"]: d["found"] for d in score_alerts(day1_rules_only["alerts"], truth)["details"]}
    assert found["after_hours_person"] and found["loitering"]
