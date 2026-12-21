"""The agent must never tell the owner there is nothing to worry about while a serious alert is open.
Found on 10 Dec: asked "Should I worry about today?", the live agent once answered "no cause for worry"
on day 1, which has an open CRITICAL parcel theft (L-001). These tests need no API key."""
from backend.agent import agent

REASSURING = "No cause for worry. It was a quiet day with only residents and expected visitors [day1-00674]."


def test_reassuring_answer_is_rewritten_to_lead_with_open_alerts():
    text, alerts, changed = agent.alert_guard("day1", "Should I worry about today?", REASSURING)
    assert changed
    assert text.startswith("Yes, you should check this")
    assert "No cause for worry" not in text
    ids = {a["alert_id"] for a in alerts}
    assert {"A-001", "L-001", "A-007"} <= ids, "intrusion, parcel theft and smoke must all be listed"
    assert all(a["severity"] in ("EMERGENCY", "CRITICAL", "WARNING") for a in alerts)
    assert all(a["alert_id"] in text for a in alerts)
    assert "[day1-00674]" in text, "the rest of the answer and its citation are kept"


def test_answer_that_already_leads_with_alerts_is_left_alone():
    good = "Yes. L-001 CRITICAL: a package was taken from the front porch at 15:21 [day1-01006]."
    text, alerts, changed = agent.alert_guard("day1", "Anything I should know after 15:00 and before 16:00?", good)
    assert alerts and not changed and text == good


def test_time_window_limits_the_alerts():
    _, alerts, _ = agent.alert_guard("day1", "Should I be worried about anything after 22:00?", "All clear.")
    assert {a["alert_id"] for a in alerts} == {"A-006", "A-007", "A-008"}


def test_other_questions_are_not_touched():
    text, alerts, changed = agent.alert_guard("day1", "Show all truck events", "No issues with the truck.")
    assert (text, alerts, changed) == ("No issues with the truck.", [], False)


def test_guard_runs_on_the_model_answer(monkeypatch):
    """Wiring check: whatever the model says, answer() passes it through the guard."""
    monkeypatch.setattr(agent, "run_loop", lambda *a, **k: {"answer": REASSURING, "trace": [], "citations": []})
    out = agent.answer("day1", "Should I worry about today?")
    assert out["answer"].startswith("Yes, you should check this")
    assert any(s["type"] == "guard" for s in out["trace"])


def test_model_is_told_about_open_alerts_before_answering():
    hint = agent.alert_hint("day1", "Should I worry about today?")
    assert "L-001" in hint and "Do not say there is nothing to worry about" in hint
    assert agent.alert_hint("day1", "Show all truck events") == ""
