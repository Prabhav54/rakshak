"""Uploaded-video rules, on hand-written readings (no model call)."""
from backend.video.clip import ClipIncident, ClipReading, assemble


def obj(ref="P1", kind="person", label="person", action="walking", area="yard", details=""):
    return {"ref": ref, "kind": kind, "label": label, "action": action, "area": area, "details": details}


def reading(*frames, incidents=(), setting="home"):
    return ClipReading(setting=setting, summary="s", incidents=list(incidents),
                       frames=[{"index": i, "caption": "c", "objects": o} for i, o in enumerate(frames)])


def kinds(out):
    return {(a["type"], a["severity"]) for a in out["alerts"]}


def test_fire_is_an_emergency_at_any_hour():
    out = assemble(reading([obj("H1", "hazard", "smoke", "unknown", "parking")]), [0.0], "14:00")
    assert kinds(out) == {("fire_smoke", "EMERGENCY")} and out["level"] == "EMERGENCY"


def test_person_at_night_warns_and_staying_is_loitering():
    assert kinds(assemble(reading([obj()], [obj()]), [0.0, 5.0], "00:00")) == {("night_person", "WARNING")}
    assert kinds(assemble(reading([obj()], [obj()]), [0.0, 30.0], "00:00")) == {("loitering", "CRITICAL")}


def test_daytime_walker_and_night_street_stay_quiet():
    assert assemble(reading([obj()]), [0.0], "14:00")["level"] == "CLEAR"
    assert assemble(reading([obj(area="street")]), [0.0], "00:00")["level"] == "CLEAR"
    assert assemble(reading([obj()], setting="public_street"), [0.0], "00:00")["level"] == "CLEAR"


def test_climbing_person_down_and_weapon():
    out = assemble(reading([obj(action="climbing", area="fence")], [obj("P2", action="lying_down")],
                           [obj("O1", "object", "crowbar", "unknown")]), [0.0, 2.0, 4.0], "14:00")
    assert {k for k, _ in kinds(out)} == {"forced_entry", "person_down", "weapon"}


def inc(**kw):
    return ClipIncident(**({"type": "theft", "severity": "WARNING", "message": "Bag taken", "frames": [0],
                            "confidence": 0.9, "reasoning": "r", "recommendation": "x"} | kw))


def test_model_can_add_but_weak_or_unsupported_incidents_are_dropped():
    out = assemble(reading([obj()], incidents=[inc(), inc(frames=[9]), inc(confidence=0.2)]), [0.0], "14:00")
    assert [a["source"] for a in out["alerts"]] == ["model"] and len(out["dropped"]) == 2


def test_model_cannot_lower_a_rule_alert():
    out = assemble(reading([obj(action="climbing")], incidents=[inc(type="forced_entry", severity="INFO")]),
                   [0.0], "14:00")
    assert [(a["severity"], a["source"]) for a in out["alerts"]] == [("CRITICAL", "rule+model")]


def test_log_reads_like_the_brief():
    out = assemble(reading([obj("V1", "vehicle", "pickup truck", "parked", "driveway", "blue")]), [0.0], "12:00")
    assert out["logs"][0]["text"] == "Pickup truck (blue) spotted at driveway, 12:00."


def test_several_people_at_night_are_one_alert():
    out = assemble(reading([obj("P1"), obj("P2", area="inside_vehicle")]), [0.0], "00:00")
    assert [a["message"] for a in out["alerts"]] == ["2 people on the property at night"]


def test_model_theft_joins_the_rule_alert_for_the_same_moment():
    out = assemble(reading([obj(action="tampering", area="street")], incidents=[inc(type="theft")]), [0.0], "14:00")
    assert [(a["type"], a["source"]) for a in out["alerts"]] == [("forced_entry", "rule+model")]
    assert out["alerts"][0]["message"] == "Person tampering with something on the street"


def test_camera_tampering_is_vandalism():
    r = reading([obj(action="tampering", area="sidewalk")])
    r.frames[0].caption = "A masked person tapes over the security camera."
    out = assemble(r, [0.0], "23:30")
    assert ("vandalism", "CRITICAL") in kinds(out)


def test_same_model_incident_from_two_batches_is_one_alert():
    out = assemble(reading([obj()], [obj()], incidents=[inc(frames=[0]), inc(frames=[1])]), [0.0, 2.0], "14:00")
    assert len(out["alerts"]) == 1 and out["alerts"][0]["frames"] == [0, 1]


def test_streaming_batches_carry_memory(monkeypatch):
    """Two batches: the second sees the first one's things and continues the frame numbering."""
    from backend.video import clip
    seen = {}

    class Fake:
        def complete_frames(self, job, prompt, schema, images, labels, chain):
            seen.setdefault("prompts", []).append(prompt)
            seen.setdefault("labels", []).append(labels)
            i = int(labels[0].split()[1])
            frames = [{"index": i + k, "caption": "c", "objects": [obj()]} for k in range(len(images))]
            return ClipReading(summary=f"after {i}", frames=frames, incidents=[]), "fake", {}

    monkeypatch.setattr(clip, "get_llm", lambda: Fake())
    one = clip.analyse([(0.0, b"a"), (5.0, b"b")], 30, "00:00")
    two = clip.analyse([(25.0, b"c")], 30, "00:00", prior=one["state"])
    assert seen["labels"][1] == ["Frame 2 at 25.0s:"]
    assert "P1 person" in seen["prompts"][1] and "start of the clip" in seen["prompts"][0]
    assert len(two["frames"]) == 3 and two["summary"] == "after 2"
    # the person stayed 25 s across the two batches: loitering needs memory of the first batch
    assert ("loitering", "CRITICAL") in kinds(two)


def test_climber_at_night_gets_one_alert_not_two():
    out = assemble(reading([obj(action="climbing", area="fence")], [obj(area="sidewalk")]), [0.0, 2.0], "23:30")
    assert kinds(out) == {("forced_entry", "CRITICAL")}
    assert out["logs"][0]["text"].startswith("Person climbing at fence")


def test_tampering_that_turns_out_to_be_a_camera_is_one_alert():
    r = reading([obj(action="tampering", area="sidewalk")], [obj(action="tampering", area="sidewalk")])
    r.frames[1].caption = "The person tapes over the camera."
    out = assemble(r, [0.0, 3.0], "23:30")
    assert kinds(out) == {("vandalism", "CRITICAL")} and out["alerts"][0]["frame"] == 0
