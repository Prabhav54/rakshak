"""One incident, one alert.

A new rule alert either opens an incident or joins one that is already open:
  - a rule that lists `escalates` joins an alert of those kinds on the same entity from the last 30 min
    (after-hours person -> loitering -> attempted entry);
  - a return (RETURN_AFTER_ALERT) joins the earlier incident it returns to, however long ago that was;
  - for 30 min after a return, any other security alert on that person joins the same incident, so the
    returner does not also show up as a fresh "unknown person".
Joining adds a step to the incident's thread and raises its severity if the new alert is more serious.
Used by the day pipeline and by the live "Try it" page, so both behave the same.
"""
from backend.core.rules import SEVERITY_RANK
from backend.core.schemas import Alert

FOLD_S = 1800


def step(alert: Alert, kind: str, text: str, by: str | None = None, **extra) -> dict:
    return {"ts": alert.ts, "sec": alert.sec, "step": kind, "kind": alert.kind, "severity": alert.severity,
            "text": text, "by": by} | extra


class Incidents:
    def __init__(self, alerts: list[Alert]):
        self.alerts = alerts                              # shared with the caller; open incidents live here
        self.returned: dict[str, tuple[Alert, int]] = {}  # entity_id -> (incident, sec of the return)

    def prior(self, entity_id: str, sec: int) -> Alert | None:
        """The latest WARNING-or-worse security alert on this entity before sec."""
        return next((a for a in reversed(self.alerts) if a.category == "security" and a.sec < sec
                     and entity_id in a.entity_ids and SEVERITY_RANK[a.severity] >= 1), None)

    def target(self, alert: Alert, rule) -> Alert | None:
        if not alert.entity_ids:
            return None
        if rule.escalates:
            hit = next((a for a in reversed(self.alerts) if a.kind in rule.escalates and alert.sec - a.sec < FOLD_S
                        and set(a.entity_ids) & set(alert.entity_ids)), None)
            if hit:
                return hit
        if alert.kind == "return_after_warning":
            return self.prior(alert.entity_ids[0], alert.sec)
        if alert.category == "security":
            for eid in alert.entity_ids:
                inc, at = self.returned.get(eid, (None, 0))
                if inc and alert.sec - at < FOLD_S:
                    return inc
        return None

    def fold(self, target: Alert, alert: Alert, rule) -> bool:
        """Add alert to target's thread. Returns True when it changed the incident's headline."""
        higher = SEVERITY_RANK[alert.severity] > SEVERITY_RANK[target.severity]
        returning = alert.kind == "return_after_warning"
        first = not any(s.get("step") in ("escalated", "returned") for s in target.thread)
        headline = higher or returning or (first and bool(rule.escalates))
        if higher:
            target.severity = alert.severity
        if headline:
            target.message, target.recommendation = alert.message, alert.recommendation
        target.evidence_frame_ids = list(dict.fromkeys(target.evidence_frame_ids + alert.evidence_frame_ids))
        if returning:
            target.status = "open"
            for eid in alert.entity_ids:
                self.returned[eid] = (target, alert.sec)
            target.thread.append(step(alert, "returned", f"Returned: {alert.message}", rule.id))
        elif headline:
            target.thread.append(step(alert, "escalated", f"Escalated to {alert.severity}: {alert.message}", rule.id))
        else:
            target.thread.append(step(alert, "update", f"Also: {alert.message}", rule.id))
        return headline
