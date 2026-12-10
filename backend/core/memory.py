"""Entity memory: turns per-frame objects into tracked things with stable IDs.

Re-identification is a small points system. For each new object we score it against every
remembered entity of the same kind and take the best match above MATCH_THRESHOLD:

    plate equal                 +5   (decisive)      plate different    reject
    colour equal                +2                   colour different    -3
    make / model equal          +2 each              different           -3 each
    clothing words overlap      +2                   no overlap          -3
    same label                  +1
    seen in this zone < 10 min  +1

Missing attributes score 0, so "a blue pickup truck" still matches a remembered "blue Ford F150".
Contradictions cost more than agreements earn, so a grey car never merges into the white Tesla.
"""
import os
import re
from difflib import SequenceMatcher

from backend.core.clock import in_window, sec_of_iso
from backend.core.schemas import Entity, ObjectObs
from backend.core.site import load_site

MATCH_THRESHOLD = 2
VEHICLE_GROUPS = [{"pickup truck", "truck", "pickup"}, {"car", "sedan", "hatchback", "suv"}, {"van"},
                  {"motorbike", "scooter"}]
PERSON_LABELS = {"person", "man", "woman", "worker", "courier", "pedestrian", "figure"}
STOP = {"a", "an", "the", "in", "with", "and", "of"}
PREFIX = {"person": "P", "vehicle": "V", "animal": "A", "object": "O", "hazard": "H"}


def same_type(kind: str, a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    if kind == "vehicle":
        return any(a in g and b in g for g in VEHICLE_GROUPS) or "vehicle" in (a, b)
    if kind == "person":
        return a in PERSON_LABELS and b in PERSON_LABELS
    return False


def words(s: str | None) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in STOP}


def norm(s: str | None) -> str | None:
    if s is None:
        return None
    s = re.sub(r"[^a-z0-9]", "", s.lower())
    return {"gray": "grey"}.get(s, s) or None


CLOTHING_COLORS = {"red", "blue", "navy", "grey", "gray", "black", "white", "yellow", "green", "brown", "dark", "orange"}


# Re-ID v2 (garment groups + typo tolerance): the held-out day3 showed one person split into several
# entities by wording alone ("black cap" / "black hat", "blue outfit" / "blue uniform", "navy swetr").
REID_V2 = os.getenv("REID_V2", "1") == "1"  # on since 2026-12-10 (E10); REID_V2=0 for the old matcher
GARMENT_GROUPS = [{"cap", "hat", "beanie", "baseball"}, {"parka", "jacket", "coat", "windbreaker", "anorak"},
                  {"outfit", "uniform", "overalls", "coveralls", "workwear"}, {"hoodie", "sweatshirt", "sweater", "jumper"},
                  {"vest", "hivis", "tabard"}]


def canon(w: str) -> str:
    """Map a word to its garment group (or a near-spelling of a known word) when REID_V2 is on."""
    for i, g in enumerate(GARMENT_GROUPS):
        if w in g:
            return f"g{i}"
    for i, g in enumerate(GARMENT_GROUPS):
        if any(SequenceMatcher(None, w, x).ratio() >= 0.8 for x in g):
            return f"g{i}"
    return w


SHADES = r"red|blue|grey|green|yellow|brown|orange|pink|purple|black|white"


def colour_words(text: str) -> str:
    """One name per colour (v4): IR footage and different writers say "dark hoodie" for a black one.
    dark blue / navy blue -> navy, other shaded colours -> the colour, lone dark -> black, lone light -> white."""
    t = (text or "").lower().replace("gray", "grey")
    t = re.sub(r"\b(dark|navy)[\s-]+blue\b", "navy", t)
    t = re.sub(rf"\b(dark|light|pale|bright)[\s-]+(?=({SHADES})\b)", "", t)
    t = re.sub(r"\bdark\b", "black", t)
    return re.sub(r"\blight\b", "white", t)


def clothing_match(a: str, b: str) -> bool:
    """'grey jacket' vs 'red jacket' must NOT match: colours must agree and garments must agree."""
    if REID_V2:
        a, b = colour_words(a), colour_words(b)
    wa, wb = words(a), words(b)
    if REID_V2:
        wa, wb = {canon(w) for w in wa}, {canon(w) for w in wb}
    ca, cb = wa & CLOTHING_COLORS, wb & CLOTHING_COLORS
    ga, gb = wa - CLOTHING_COLORS, wb - CLOTHING_COLORS
    if ca and cb and not ca & cb:
        return False
    if ga and gb and not ga & gb:
        return False
    return bool(wa & wb)


def match_score(obs: ObjectObs, ent: Entity, zone: str, sec: int, last_zone_sec: dict) -> float:
    sig = ent.signature
    if obs.kind != ent.kind or not same_type(obs.kind, obs.label, ent.label):
        return float("-inf")
    if obs.kind in ("object", "hazard"):
        # Static things are identified by what they are and where they are.
        # A package that was already taken away cannot be seen again: a new box is a new entity.
        if ent.label == "package" and not ent.on_site:
            return float("-inf")
        return 3.0 if zone in ent.zones_visited else float("-inf")
    score = 0.0
    if obs.plate and sig.get("plate"):
        if norm(obs.plate) != norm(sig["plate"]):
            return float("-inf")
        score += 5
    for attr in ("color", "make", "model"):
        a, b = norm(getattr(obs, attr)), norm(sig.get(attr))
        if a and b:
            score += 2 if a == b else -3
    if obs.clothing and sig.get("clothing"):
        score += 2 if clothing_match(obs.clothing, sig["clothing"]) else -3
    if obs.label.lower() == ent.label.lower():
        score += 1
    if sec - last_zone_sec.get((ent.entity_id, zone), -10**9) < 600:
        score += 1
    if sec - max((s for (eid, _), s in last_zone_sec.items() if eid == ent.entity_id), default=-10**9) < 300:
        score += 1  # seen anywhere in the last 5 minutes: probably the same thing moving
    return score


class Memory:
    def __init__(self):
        self.entities: dict[str, Entity] = {}
        self.counters = {k: 0 for k in PREFIX}
        self.last_zone_sec: dict[tuple[str, str], int] = {}
        self.track: dict[str, list[tuple]] = {}  # entity_id -> [(sec, zone, action, frame_id)]
        site = load_site()
        self.allow_vehicles = site["allowlist"]["vehicles"]
        self.allow_people = site["allowlist"]["people"]
        self.expected = site["owner_context"]["expected_visitors"]

    def new_id(self, kind: str) -> str:
        self.counters[kind] += 1
        return f"{PREFIX[kind]}-{self.counters[kind]:03d}"

    def resolve(self, obs: ObjectObs, zone: str, ts: str, frame_id: str, taken: set[str],
                carried: bool = False) -> tuple[Entity, bool]:
        """Find (or create) the entity for this object. Returns (entity, is_new).
        carried=True: a parcel in someone's hands is the parcel they picked up, wherever they are now."""
        sec = sec_of_iso(ts)
        best, best_score = None, MATCH_THRESHOLD - 0.001
        if carried:
            held = [e for e in self.entities.values() if e.label == obs.label and e.entity_id not in taken
                    and (e.on_site or e.carried_by)]
            best = max(held, key=lambda e: e.last_seen, default=None)
        for ent in ([] if best else self.entities.values()):
            if ent.entity_id in taken:  # two objects in one frame are two different things
                continue
            s = match_score(obs, ent, zone, sec, self.last_zone_sec)
            if s > best_score:
                best, best_score = ent, s
        is_new = best is None
        if is_new:
            best = Entity(entity_id=self.new_id(obs.kind), kind=obs.kind, label=obs.label, signature={},
                          first_seen=ts, last_seen=ts)
            self.entities[best.entity_id] = best
        sig = best.signature
        for attr in ("color", "make", "model", "clothing", "plate"):
            val = getattr(obs, attr)
            if val and not sig.get(attr):
                sig[attr] = val
        if obs.label.lower() not in ("person", "car", "vehicle") and best.label in ("person", "car", "vehicle"):
            best.label = obs.label  # keep the more specific label
        best.last_seen = ts
        best.sightings.append(frame_id)
        if zone not in best.zones_visited:
            best.zones_visited.append(zone)
        self.last_zone_sec[(best.entity_id, zone)] = sec
        self.track.setdefault(best.entity_id, []).append((sec, zone, obs.action, frame_id))
        self.check_allowlist(best, zone, sec)
        return best, is_new

    def check_allowlist(self, ent: Entity, zone: str, sec: int):
        sig = ent.signature
        if ent.kind == "vehicle" and not ent.known:
            for v in self.allow_vehicles:
                plate_ok = sig.get("plate") and norm(sig["plate"]) == norm(v["plate"])
                looks_ok = norm(sig.get("color")) == norm(v["color"]) and norm(sig.get("make")) == norm(v["make"])
                if plate_ok or looks_ok:
                    ent.known, ent.known_as = True, v["name"]
        if ent.kind == "person" and not ent.known and sig.get("clothing"):
            for p in self.allow_people:
                if clothing_match(p["clothing"], sig["clothing"]):
                    ent.known, ent.known_as = True, p["name"]
            for v in self.expected:
                if clothing_match(v["clothing"], sig["clothing"]) and zone in v["zones"] \
                        and in_window(sec, v["from"], v["to"]):
                    ent.expected = f"{v['who']} ({v['from']}-{v['to']})"

    def display_name(self, ent: Entity) -> str:
        sig = ent.signature
        if ent.known_as:
            base = ent.known_as
            if ent.kind == "vehicle":
                base = " ".join(x for x in (sig.get("color"), sig.get("make"), sig.get("model")) if x) or base
            return base[0].upper() + base[1:]
        if ent.kind == "person":
            return f"Person in {sig['clothing']}" if sig.get("clothing") else "Person"
        if ent.kind == "vehicle":
            if sig.get("make"):
                parts = [sig.get("color"), sig.get("make"), sig.get("model")]
            else:
                parts = [sig.get("color"), ent.label]
            name = " ".join(p for p in parts if p)
        else:
            name = " ".join(p for p in (sig.get("color") if ent.kind != "hazard" else None, ent.label) if p)
        return name[0].upper() + name[1:]

    def snapshot(self) -> list[dict]:
        return [dict(e.model_dump(), name=self.display_name(e)) for e in self.entities.values()]
