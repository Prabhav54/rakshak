"""Plain English -> alert rule, with a human approval step and a backtest.

1. Gemini turns "alert me if anyone is near the pool after 10pm" into a rule in our YAML schema.
2. We validate it (schema + real zone names + real event types). Invalid output is rejected, not patched.
3. The UI shows the YAML as a diff for the owner to approve.
4. Backtest: replay the stored events of past days through just this rule and report when it would
   have fired, so the owner sees the effect before switching it on.
"""
import json
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from backend.core.memory import Memory
from backend.core.rules import Action, Rule, RuleEngine, RuleSet, When, load_rules
from backend.core.schemas import Entity, Event
from backend.core.site import load_site
from backend.llm.gemini import LLMUnavailable, get_llm

ROOT = Path(__file__).resolve().parents[2]
PROMPT = ROOT / "prompts" / "rule_compiler_v1.md"
EXAMPLES_PATH = ROOT / "data" / "processed" / "rule_examples.json"
EVENT_TYPES = {"FIRST_SEEN", "ZONE_SIGHTING", "ENTER", "EXIT", "DWELL", "STATE_OBSERVED", "STATE_CHANGE",
               "OBJECT_LEFT", "OBJECT_REMOVED", "CARRIED", "HAZARD", "LOW_VISIBILITY", "BATTERY_LOW", "WIND_HIGH", "GPS_LOST",
               "GEOFENCE_BREACH"}


class Compiled(BaseModel):
    understood: bool
    explanation: str
    kind: str = "custom"
    category: str = "security"
    severity: str = "WARNING"
    when: When | None = None
    message: str = ""
    recommendation: str = ""
    action: Action = Action()
    cooldown_min: float = 30
    cooldown_by: str = "entity"


def cached_compile(text: str) -> dict | None:
    if EXAMPLES_PATH.exists():
        return json.loads(EXAMPLES_PATH.read_text()).get(text.strip().lower())
    return None


def validate(c: Compiled) -> list[str]:
    problems = []
    zones = {z["id"] for z in load_site()["zones"]}
    if c.when is None:
        return ["no conditions"]
    bad_events = set(c.when.event) - EVENT_TYPES
    if bad_events:
        problems.append(f"unknown event types {sorted(bad_events)}")
    if isinstance(c.when.zones, list) and set(c.when.zones) - zones:
        problems.append(f"unknown zones {sorted(set(c.when.zones) - zones)}")
    if isinstance(c.when.zones, str) and c.when.zones != "restricted":
        problems.append("zones must be a list or 'restricted'")
    if c.when.time and "-" not in c.when.time:
        problems.append("time must look like HH:MM-HH:MM")
    return problems


def compile_rule(text: str) -> dict:
    site = load_site()
    zones = ", ".join(f"{z['id']} ({z['name']})" for z in site["zones"])
    existing = [r.id for r in load_rules().rules]
    prompt = PROMPT.read_text().replace("{request}", text).replace("{zones}", zones)
    try:
        c, model, _ = get_llm().complete_json("rule_compiler", prompt, Compiled, chain="fast")
    except (LLMUnavailable, ValueError, ValidationError) as e:
        return {"ok": False, "error": "The rule compiler is unavailable right now (AI quota). Try an example request.",
                "detail": str(e)[:200]}
    if not c.understood:
        return {"ok": False, "error": c.explanation}
    problems = validate(c)
    if problems:
        return {"ok": False, "error": "The draft rule did not pass validation: " + "; ".join(problems),
                "explanation": c.explanation}
    rule_id = f"R{len(existing) + 1:02d}"
    rule = Rule(id=rule_id, kind=c.kind, category=c.category if c.category in ("security", "safety", "flight", "perception") else "security",
                severity=c.severity if c.severity in ("INFO", "WARNING", "CRITICAL", "EMERGENCY") else "WARNING",
                when=c.when, message=c.message, recommendation=c.recommendation, action=c.action,
                cooldown_min=c.cooldown_min, cooldown_by=c.cooldown_by if c.cooldown_by in ("entity", "zone", "rule") else "entity")
    data = rule.model_dump(exclude_none=True, exclude_defaults=False)
    data["when"] = {k: v for k, v in data["when"].items() if v not in (None, False)}
    yaml_text = yaml.safe_dump([data], sort_keys=False)
    diff = "\n".join("+ " + line for line in yaml_text.splitlines())
    return {"ok": True, "request": text, "explanation": c.explanation, "rule": data, "yaml": yaml_text, "diff": diff,
            "model": model, "backtest": backtest(data, ["day1", "day2"])}


def backtest(rule: dict, scenarios: list[str]) -> dict:
    """Replay stored events through this one rule. Entities come from the stored memory snapshot."""
    try:
        r = Rule.model_validate(rule)
    except ValidationError as e:
        return {"error": str(e)[:300]}
    out = {}
    for name in scenarios:
        folder = ROOT / "data" / "processed" / name
        if not folder.exists():
            continue
        mem = Memory()
        for e in json.loads((folder / "entities.json").read_text()):
            mem.entities[e["entity_id"]] = Entity.model_validate({k: v for k, v in e.items() if k != "name"})
        engine = RuleEngine(RuleSet(rules=[r], suppress=load_rules().suppress), mem)
        fired = []
        for ev in json.loads((folder / "events.json").read_text()):
            for alert, _ in engine.evaluate(Event.model_validate(ev)):
                fired.append({"time": alert.ts[11:16], "message": alert.message, "evidence": alert.evidence_frame_ids[:2]})
        out[name] = {"would_fire": len(fired), "fires": fired[:20], "suppressed": len(engine.decisions)}
    return out
