"""Data shapes shared by every stage. Perception output is the contract: text frames and real video
frames both become an Observation, and nothing downstream knows which source it came from."""
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["person", "vehicle", "animal", "object", "hazard"]
Action = Literal["entering", "leaving", "parked", "moving", "standing", "tampering", "walking", "carrying",
                 "picking_up", "dropping_off", "working", "passing", "climbing", "crouching", "grazing",
                 "unknown"]
Severity = Literal["INFO", "WARNING", "CRITICAL", "EMERGENCY"]


class ObjectObs(BaseModel):
    label: str = Field(description="Short noun: person, car, pickup truck, van, deer, fox, package, gate, smoke, ...")
    kind: Kind
    color: str | None = None
    make: str | None = None
    model: str | None = None
    clothing: str | None = Field(None, description="Main clothing item with colour, e.g. 'red jacket'")
    plate: str | None = None
    action: Action = "unknown"
    state: str | None = Field(None, description="Only for things with a state, e.g. gate 'open' or 'closed'")
    confidence: float = Field(0.8, ge=0, le=1)


class FrameReading(BaseModel):
    """What the perception model returns for one frame."""
    frame_id: str
    objects: list[ObjectObs]
    visibility: Literal["good", "poor"] = "good"


class PerceptionBatch(BaseModel):
    frames: list[FrameReading]


class Observation(BaseModel):
    frame_id: str
    ts: str
    sec: int
    mission_id: str
    zone: str
    source: Literal["scripted", "vlm"] = "scripted"
    objects: list[ObjectObs]
    lighting: Literal["day", "night"]
    visibility: Literal["good", "poor"]
    raw_description: str
    perceived_by: str = ""  # model id, "regex" or "cache"


class Entity(BaseModel):
    entity_id: str
    kind: Kind
    label: str
    signature: dict
    first_seen: str
    last_seen: str
    sightings: list[str] = []
    zones_visited: list[str] = []
    known: bool = False
    known_as: str | None = None
    expected: str | None = None  # owner said this visitor was expected
    entries: list[str] = []
    exits: list[str] = []
    on_site: bool = False
    carried_by: str | None = None  # a parcel in someone's hands moves with them
    carrying: list[str] = []       # high-risk items a person was seen with (crowbar, ladder, ...)
    notes: str = ""


class Event(BaseModel):
    event_id: str
    ts: str
    sec: int
    type: str
    entity_id: str | None = None
    zone: str | None = None
    frame_ids: list[str] = []
    details: dict = {}


class Alert(BaseModel):
    alert_id: str
    ts: str
    sec: int
    kind: str
    severity: Severity
    category: Literal["security", "safety", "flight", "perception"]
    source: Literal["rule", "llm"]
    rule_id: str | None = None
    zone: str | None = None
    message: str
    evidence_frame_ids: list[str] = []
    entity_ids: list[str] = []
    confidence: float = 1.0
    recommendation: str = ""
    status: Literal["open", "acked", "dismissed", "false_positive"] = "open"
    model: str | None = None           # LLM alerts: which model and prompt produced it
    prompt_version: str | None = None
    reasoning: str = ""
    trigger: str | None = None          # LLM alerts: "patrol_end" sweep or the event that prompted the call
    # One incident, one alert: escalations, verification results and linked decisions are steps on it.
    thread: list[dict] = []
    linked_to: str | None = None


class LogLine(BaseModel):
    ts: str
    sec: int
    text: str
    entity_id: str | None = None
    frame_id: str


class VideoFrameReading(BaseModel):
    """What the vision model returns for one real video frame or uploaded image."""
    frame_id: str
    caption: str
    zone: str
    objects: list[ObjectObs]
    visibility: str = "good"


class VideoBatch(BaseModel):
    frames: list[VideoFrameReading]
