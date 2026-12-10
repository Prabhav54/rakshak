"""v4: memory changes the decision. A returning suspect joins their earlier incident, hands on the gate
latch raise an attempted-entry alert, a carried crowbar shows up in the alert, and colour synonyms re-ID."""
from backend.core.events import EventBuilder
from backend.core.incidents import Incidents
from backend.core.memory import Memory, clothing_match, match_score
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import ObjectObs, Observation


TEL = {"battery_pct": 80, "phase": "PATROL", "wind_mps": 3, "gps_ok": True, "x_m": None, "y_m": None}


def person(clothing, action="standing"):
    return ObjectObs(label="person", kind="person", clothing=clothing, action=action)


class Site:
    """A tiny pipeline: memory, events, rules and incident folding, like DayRun and the Try page."""
    def __init__(self):
        self.mem = Memory()
        self.builder = EventBuilder(self.mem)
        self.engine = RuleEngine(load_rules(), self.mem)
        self.alerts = []
        self.incidents = Incidents(self.alerts)
        self.builder.prior_incident = self.incidents.prior
        self.n = 0

    def see(self, hhmm, zone, objects, text="", mission="P1"):
        h, m = map(int, hhmm.split(":"))
        sec = h * 3600 + m * 60 + self.n % 60
        self.n += 1
        o = Observation(frame_id=f"f{self.n}", ts=f"2026-12-08T{hhmm}:{sec % 60:02d}", sec=sec, mission_id=mission,
                        zone=zone, objects=objects, lighting="night", visibility="good", raw_description=text)
        events = self.builder.process(o, TEL)
        out = []
        for ev in events:
            for alert, rule in self.engine.evaluate(ev):
                target = self.incidents.target(alert, rule)
                if target:
                    self.incidents.fold(target, alert, rule)
                else:
                    alert.thread = [{"step": "raised", "kind": alert.kind, "sec": alert.sec}]
                    self.alerts.append(alert)
                out.append(alert)
        return events, out


def test_dark_and_black_hoodie_are_the_same_person_at_night():
    assert clothing_match("dark hoodie", "black hoodie")
    assert clothing_match("dark blue jacket", "navy jacket")
    assert clothing_match("gray coat", "grey coat")
    assert not clothing_match("dark hoodie", "white hoodie")
    mem = Memory()
    first, _ = mem.resolve(person("dark hoodie"), "main_gate", "2026-12-08T00:01:00", "f1", set())
    again, is_new = mem.resolve(person("black hoodie", "climbing"), "perimeter_fence_north",
                                "2026-12-08T02:14:00", "f2", set())
    assert not is_new and again.entity_id == first.entity_id


def test_returning_suspect_joins_the_earlier_incident_at_its_severity():
    site = Site()
    for k in range(5):  # 00:01-00:05 at the gate: after-hours, then loitering escalates to CRITICAL
        site.see(f"00:0{k + 1}", "main_gate", [person("dark hoodie")])
    assert len(site.alerts) == 1 and site.alerts[0].severity == "CRITICAL"
    incident = site.alerts[0]
    events, raised = site.see("02:14", "main_gate", [person("dark hoodie")], mission="P2")
    assert "RETURN_AFTER_ALERT" in [e.type for e in events]
    ret = next(a for a in raised if a.kind == "return_after_warning")
    assert ret.severity == "CRITICAL"                       # not the generic WARNING
    assert "back at the main gate, " in ret.message and "after the CRITICAL incident" in ret.message
    assert len(site.alerts) == 1                            # no new "unknown person" alert
    assert incident.thread[-1]["step"] in ("returned", "update")
    assert any(s["step"] == "returned" for s in incident.thread)
    assert any("back at main gate" in l.text for l in site.builder.logs)


def test_trying_the_gate_latch_is_attempted_entry():
    site = Site()
    events, raised = site.see("02:14", "main_gate", [person("dark hoodie", "tampering")],
                              text="the person in the dark hoodie is trying the gate latch")
    assert "TAMPERING" in [e.type for e in events]
    assert any(a.kind == "attempted_entry" and a.severity == "CRITICAL" for a in [*raised, *site.alerts]) or \
        any(s.get("kind") == "attempted_entry" for a in site.alerts for s in a.thread)
    assert site.alerts[0].severity == "CRITICAL"
    assert "Siren" in site.alerts[0].recommendation
    assert any(l.text == "Person in dark hoodie trying the main gate latch, 02:14." for l in site.builder.logs)


def test_crowbar_is_attached_to_the_person_and_named_in_the_alert():
    site = Site()
    crowbar = ObjectObs(label="crowbar", kind="object", action="carrying")
    _, raised = site.see("02:14", "perimeter_fence_north", [person("black hoodie", "climbing"), crowbar],
                         text="black hoodie with a crowbar climbing over the fence")
    assert [e.kind for e in site.mem.entities.values()] == ["person"]   # no separate crowbar entity
    alert = next(a for a in raised if a.kind == "intrusion")
    assert alert.message == "Intruder with a crowbar at north fence, 02:14."
    assert "possible forced entry" in alert.recommendation
    assert any("with a crowbar spotted" in l.text for l in site.builder.logs)


def test_crowbar_from_the_frame_text_when_the_model_leaves_it_out():
    site = Site()
    _, raised = site.see("02:14", "perimeter_fence_north", [person("black hoodie", "climbing")],
                         text="someone in a black hoodie with a crowbar climbing over the fence")
    assert "with a crowbar" in raised[0].message
