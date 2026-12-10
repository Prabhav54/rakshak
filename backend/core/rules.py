"""Brain 1: deterministic alert rules from a YAML file.

Each rule is a filter over events. A rule fires when every condition in `when` holds, unless a
cooldown blocks it. When a rule would fire but the entity is allowlisted, expected, or covered by a
suppression, we record that decision too, so the UI can answer "why didn't this alert?".
"""
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from backend.core.clock import hhmm, hhmmss, in_window
from backend.core.events import with_items
from backend.core.memory import Memory
from backend.core.schemas import Alert, Event, Severity
from backend.core.site import load_site, zone_name

SEVERITY_RANK = {"INFO": 0, "WARNING": 1, "CRITICAL": 2, "EMERGENCY": 3}
RULES_PATH = Path(__file__).resolve().parents[2] / "data" / "rules.yaml"


class When(BaseModel):
    event: list[str]
    entity_kind: list[str] | None = None
    labels: list[str] | None = None
    zones: list[str] | str | None = None  # a list, or "restricted" for the site's after-hours list
    time: str | None = None               # "22:00-06:00"
    unknown_only: bool = False
    state: str | None = None
    min_dwell_min: float | None = None


class Action(BaseModel):
    type: str = "none"  # verify | rescan | notify | none
    seconds: int = 120


class Rule(BaseModel):
    id: str
    kind: str
    category: str
    severity: Severity
    when: When
    message: str
    recommendation: str = ""
    action: Action = Field(default_factory=Action)
    cooldown_min: float = 30
    cooldown_by: str = "entity"  # entity | zone | rule
    escalates: list[str] = []    # kinds this rule escalates on the same entity instead of a new alert
    enabled: bool = True


class Suppression(BaseModel):
    id: str
    reason: str
    entity_kind: list[str] | None = None
    labels: list[str] | None = None


class RuleSet(BaseModel):
    rules: list[Rule]
    suppress: list[Suppression] = []


def load_rules(path: Path = RULES_PATH) -> RuleSet:
    return RuleSet.model_validate(yaml.safe_load(path.read_text()))


class RuleEngine:
    def __init__(self, ruleset: RuleSet, memory: Memory):
        self.rules = [r for r in ruleset.rules if r.enabled]
        self.suppress = ruleset.suppress
        self.mem = memory
        self.last_fired: dict[tuple, int] = {}
        self.decisions: list[dict] = []  # suppressed or cooled-down matches, for explainability
        self.restricted = set(load_site()["restricted_after_hours"])
        self.count = 0

    def _conditions(self, rule: Rule, ev: Event, ent) -> bool:
        w = rule.when
        if ev.type not in w.event:
            return False
        if w.entity_kind and (ent is None or ent.kind not in w.entity_kind):
            return False
        label = (ev.details.get("label") or (ent.label if ent else "") or "").lower()
        if w.labels and label not in [x.lower() for x in w.labels]:
            return False
        if w.zones:
            zones = self.restricted if w.zones == "restricted" else set(w.zones)
            if ev.zone not in zones:
                return False
        if w.time:
            start, end = w.time.split("-")
            if not in_window(ev.sec, start, end):
                return False
        if w.state and ev.details.get("state") != w.state:
            return False
        if w.min_dwell_min and ev.details.get("minutes", 0) < w.min_dwell_min:
            return False
        return True

    def _suppressed_by(self, rule: Rule, ent) -> str | None:
        if ent is None:
            return None
        for s in self.suppress:
            if (s.entity_kind and ent.kind in s.entity_kind) or (s.labels and ent.label in s.labels):
                return f"{s.id}: {s.reason}"
        if rule.when.unknown_only and ent.known:
            return f"allowlisted ({ent.known_as})"
        if rule.when.unknown_only and ent.expected:
            return f"expected visitor ({ent.expected})"
        return None

    def evaluate(self, ev: Event) -> list[tuple[Alert, Rule]]:
        ent = self.mem.entities.get(ev.entity_id) if ev.entity_id else None
        fired = []
        for rule in self.rules:
            if self._conditions(rule, ev, ent):
                reason = self._suppressed_by(rule, ent)
            else:
                # A deer in the backyard at night fails "entity_kind: person", but we still want to
                # record that it was seen and deliberately not alerted. So we re-check with the kind
                # condition removed, and only a suppression entry can match in that case.
                relaxed = rule.model_copy(update={"when": rule.when.model_copy(update={"entity_kind": None})})
                if ent is None or not self._conditions(relaxed, ev, ent):
                    continue
                reason = next((f"{s.id}: {s.reason}" for s in self.suppress
                               if (s.entity_kind and ent.kind in s.entity_kind) or (s.labels and ent.label in s.labels)),
                              None)
                if reason is None:
                    continue
            if reason:
                self.decisions.append({"ts": ev.ts, "rule_id": rule.id, "event_id": ev.event_id,
                                       "entity_id": ev.entity_id, "zone": ev.zone, "decision": "suppressed",
                                       "reason": reason})
                continue
            scope = {"entity": ev.entity_id, "zone": ev.zone, "rule": None}[rule.cooldown_by]
            key = (rule.id, scope)
            if ev.sec - self.last_fired.get(key, -10**9) < rule.cooldown_min * 60:
                continue
            self.last_fired[key] = ev.sec
            fired.append((self._make_alert(rule, ev, ent), rule))
        return fired

    def _make_alert(self, rule: Rule, ev: Event, ent) -> Alert:
        self.count += 1
        fields = {
            "zone": zone_name(ev.zone) if ev.zone else "", "time": hhmm(ev.sec), "time_s": hhmmss(ev.sec),
            "name": self.mem.display_name(ent) if ent else "", "battery": ev.details.get("battery", ""),
            "wind": ev.details.get("wind", ""), "minutes": ev.details.get("minutes", ""),
            "label": ev.details.get("label", ""), "Label": str(ev.details.get("label", "")).capitalize(),
            "with_item": with_items(ent.carrying) if ent else "",
        }
        fields |= {k: v for k, v in ev.details.items() if k not in fields and isinstance(v, (str, int, float))}
        recommendation = rule.recommendation.format(**fields)
        if ent and ent.carrying and rule.category == "security":
            recommendation += f" Carrying{with_items(ent.carrying)[5:]}: possible forced entry."
        # A return is at least as serious as the incident it returns to.
        severity = rule.severity
        prior = ev.details.get("prior_severity")
        if prior and SEVERITY_RANK[prior] > SEVERITY_RANK[severity]:
            severity = prior
        return Alert(
            alert_id=f"A-{self.count:03d}", ts=ev.ts, sec=ev.sec, kind=rule.kind, severity=severity,
            category=rule.category, source="rule", rule_id=rule.id, zone=ev.zone,
            message=rule.message.format(**fields), evidence_frame_ids=ev.frame_ids,
            entity_ids=[ev.entity_id] if ev.entity_id else [], confidence=1.0, recommendation=recommendation)
