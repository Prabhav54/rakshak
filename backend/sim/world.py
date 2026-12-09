"""A small scripted world: who is where, and when.

The scenario generator asks the world "what would a camera pointed at zone Z see at second T?".
The pipeline asks the same question at run time when the agent dispatches a verification flight
or a re-scan, so those follow-up frames come from the same ground truth as the patrol frames.
"""
import random
from dataclasses import dataclass, field

from backend.core.clock import to_sec

EMPTY_VIEWS = {
    "main_gate": ["Main gate closed, nobody around.", "Gate area clear.", "Main gate shut, no activity."],
    "street": ["Street outside is empty.", "Quiet street, no traffic.", "No vehicles on the street."],
    "driveway": ["Driveway empty.", "Nothing on the driveway.", "Driveway clear."],
    "garage": ["Garage door closed, area clear.", "Nothing near the garage.", "Garage apron empty."],
    "front_porch": ["Front porch clear.", "Nobody at the front door.", "Porch empty."],
    "front_lawn": ["Front lawn clear.", "Lawn empty, sprinklers off.", "Nothing on the front lawn."],
    "backyard": ["Backyard empty.", "Backyard clear, furniture in place.", "No movement in the backyard."],
    "pool": ["Pool area empty, cover off.", "Pool deck clear.", "Nobody at the pool."],
    "dock": ["Dock lid open, pad clear.", "Over the dock.", "Dock area clear."],
    "perimeter_fence_north": ["North fence intact, no one nearby.", "North fence line clear."],
    "perimeter_fence_south": ["South fence line clear.", "South fence intact."],
    "perimeter_fence_west": ["West fence intact, no movement.", "West fence line clear."],
    "perimeter_fence_east": ["East fence line clear.", "East fence intact, nothing nearby."],
}


@dataclass
class Segment:
    start: int
    end: int
    zone: str
    action: str
    # Shown instead of `action` when the drone lights the scene (spotlight re-scan).
    clear_action: str | None = None


@dataclass
class Actor:
    id: str
    kind: str  # person | vehicle | animal | object | hazard
    label: str
    attributes: dict
    phrases: dict[str, list[str]]
    segments: list[Segment] = field(default_factory=list)

    def at(self, t: int) -> Segment | None:
        for seg in self.segments:
            if seg.start <= t < seg.end:
                return seg
        return None


def seg(start: str, end: str, zone: str, action: str, clear_action: str | None = None) -> Segment:
    return Segment(to_sec(start), to_sec(end), zone, action, clear_action)


@dataclass
class View:
    description: str
    objects: list[dict]  # ground truth for this frame, never shown to the pipeline
    visibility: str


class World:
    def __init__(self, actors: list[Actor], fog: list[tuple[str, str, str]] | None = None):
        self.actors = actors
        # (start, end, zone) windows where the camera only gets a dark, grainy picture
        self.fog = [(to_sec(a), to_sec(b), z) for a, b, z in (fog or [])]

    def visibility(self, t: int, zone: str) -> str:
        if any(a <= t < b and z == zone for a, b, z in self.fog):
            return "poor"
        return "good"

    def view(self, t: int, zone: str, rng: random.Random, spotlight: bool = False) -> View:
        visibility = "good" if spotlight else self.visibility(t, zone)
        parts, objects = [], []
        for actor in self.actors:
            s = actor.at(t)
            if s is None or s.zone != zone:
                continue
            action = s.clear_action if (spotlight and s.clear_action) else s.action
            parts.append(rng.choice(actor.phrases[action]))
            objects.append({"actor": actor.id, "kind": actor.kind, "label": actor.label,
                            "action": action, **actor.attributes})
        if parts:
            text = "; ".join(parts)
            text = text[0].upper() + text[1:] + "."
        else:
            text = rng.choice(EMPTY_VIEWS.get(zone, ["Area clear."]))
        if visibility == "poor":
            text = "Very dark, grainy IR frame. " + text
        return View(text, objects, visibility)
