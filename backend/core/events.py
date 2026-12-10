"""Events: what changed, derived from observations + memory + telemetry.

Frames are mostly repetition. Events are the moments that matter: something new appeared, a
vehicle came in or left, a person stayed too long, a parcel disappeared, the battery ran low.
Rules, the reasoner, the log and the index all work from events.
"""
from backend.core.clock import hhmm
from backend.core.fusion import flight_flags
from backend.core.memory import Memory
from backend.core.schemas import Event, LogLine, Observation
from backend.core.site import at_zone, zone_name

DWELL_MIN = 3            # minutes in one zone before a DWELL event
DWELL_GAP_S = 240        # patrol laps take ~3 min, so a 4 min gap still counts as "still there"
REMOVABLE = {"package"}  # objects we expect to stay put until someone takes them
CARRY_ACTIONS = {"carrying", "picking_up"}
ENTER_ZONES = {"main_gate", "driveway"}
RETURN_GAP_S = 600       # away at least 10 min before a sighting counts as "back"
# Items that change what a person at night means. They are attached to the person, not tracked on their own.
HIGH_RISK = ("bolt cutters", "bolt cutter", "crowbar", "pry bar", "ladder", "weapon", "knife", "gun", "machete",
             "jerry can", "petrol can", "gas can", "balaclava", "ski mask")
TAMPER_ACTIONS = {"tampering", "climbing"}
FIXTURES = ("gate", "door", "fence", "lock", "latch", "window", "garage")


def risk_item(text: str | None) -> str | None:
    t = (text or "").lower()
    return next((item for item in HIGH_RISK if item in t), None)


def with_items(items: list[str]) -> str:
    """" with a crowbar", " with bolt cutters", "" for nothing."""
    if not items:
        return ""
    names = [i if i.endswith("s") else ("an " if i[0] in "aeiou" else "a ") + i for i in items]
    return " with " + " and ".join(names)


def gap_text(seconds: int) -> str:
    h, m = divmod(round(seconds / 60), 60)
    return f"{h} h {m} min" if h else f"{m} min"


class EventBuilder:
    def __init__(self, memory: Memory):
        self.mem = memory
        self.events: list[Event] = []
        self.logs: list[LogLine] = []
        self.stay: dict[str, dict] = {}            # entity_id -> {zone, since, last, dwell_sent}
        self.seen_in_mission: set[tuple] = set()   # (mission, entity, zone)
        self.gate_state: dict[str, str] = {}       # entity_id -> open/closed
        self.misses: dict[str, int] = {}           # removable object -> consecutive empty views
        self.flags: dict[str, bool] = {}
        self.low_vis_last: dict[str, int] = {}
        self.frame_entities: dict[str, list] = {}  # frame_id -> entity id per object
        self.log_names: list[str | None] = []      # the name each log line was written with
        # Set by the caller: entity_id, sec -> the latest WARNING+ security alert on that entity, or None.
        # This is how memory of an earlier incident changes what a new sighting means.
        self.prior_incident = None

    def emit(self, obs: Observation, type_: str, entity_id=None, zone=None, frame_ids=None, **details) -> Event:
        ev = Event(event_id=f"E-{len(self.events) + 1:04d}", ts=obs.ts, sec=obs.sec, type=type_, entity_id=entity_id,
                   zone=zone if zone is not None else obs.zone, frame_ids=frame_ids or [obs.frame_id], details=details)
        self.events.append(ev)
        return ev

    def log(self, obs: Observation, text: str, entity_id=None, name=None):
        self.logs.append(LogLine(ts=obs.ts, sec=obs.sec, text=f"{text}, {hhmm(obs.sec)}.", entity_id=entity_id,
                                 frame_id=obs.frame_id))
        self.log_names.append(name)

    def final_logs(self) -> list[LogLine]:
        """Rewrite each line with the entity's final name. Early sightings know less ("White Tesla")
        than the full day does ("White Tesla Model 3"), and one thing should have one name."""
        out = []
        for line, name in zip(self.logs, self.log_names):
            ent = self.mem.entities.get(line.entity_id or "")
            if ent and name and line.text.startswith(name):
                line = line.model_copy(update={"text": self.mem.display_name(ent) + line.text[len(name):]})
            out.append(line)
        return out

    def mission_event(self, obs: Observation, type_: str):
        self.emit(obs, type_, zone="dock")
        self.flags = {}

    def process(self, obs: Observation, telemetry: dict) -> list[Event]:
        start = len(self.events)
        self._flight(obs, telemetry)
        if obs.zone in ("unknown", "dock", "grounds") and not obs.objects:
            return self.events[start:]

        unsure = []
        if obs.visibility == "poor":
            unsure = [i for i, o in enumerate(obs.objects) if o.confidence < 0.5 or o.label == "unknown shape"]
            if unsure and obs.sec - self.low_vis_last.get(obs.zone, -10**9) > 300:
                self.low_vis_last[obs.zone] = obs.sec
                self.emit(obs, "LOW_VISIBILITY", note="Unclear shape, cannot classify")
                self.log(obs, f"Unclear shape {at_zone(obs.zone)}, re-scan requested")

        taken: set[str] = set()
        ids: list[str | None] = [None] * len(obs.objects)
        carrier_idx = next((i for i, o in enumerate(obs.objects) if o.kind == "person" and o.action in CARRY_ACTIONS
                            and i not in unsure), None)
        carried_idx = []
        self.frame_entities[obs.frame_id] = ids
        people = [i for i, o in enumerate(obs.objects) if o.kind == "person" and i not in unsure]
        holder = carrier_idx if carrier_idx is not None else (people[0] if people else None)
        items = {i: risk_item(o.label) for i, o in enumerate(obs.objects) if o.kind != "person" and risk_item(o.label)}
        if holder is None:
            items = {}  # a crowbar lying on the lawn is just an object
        for idx, o in enumerate(obs.objects):
            if idx in unsure or idx in items:
                continue  # never build memory from a guess; risky items belong to the person holding them
            carried = o.label in REMOVABLE and (o.action in CARRY_ACTIONS or carrier_idx is not None)
            ent, is_new = self.mem.resolve(o, obs.zone, obs.ts, obs.frame_id, taken, carried=carried)
            if carried:
                carried_idx.append(idx)
            taken.add(ent.entity_id)
            ids[idx] = ent.entity_id
            name = self.mem.display_name(ent)
            eid = ent.entity_id
            if idx == holder:
                # The model sometimes leaves the item out of its object list, so the frame text counts too.
                said = [i for i in (risk_item(o.clothing), risk_item(obs.raw_description)) if i]
                for item in [*items.values(), *said]:
                    if item not in ent.carrying:
                        ent.carrying.append(item)
            held = with_items(ent.carrying) if ent.kind == "person" else ""
            back = self._returned(obs, ent, is_new)

            if is_new:
                self.emit(obs, "FIRST_SEEN", eid, label=ent.label, kind=ent.kind)
                if ent.label in REMOVABLE and not carried:
                    ent.on_site = True
                    self.emit(obs, "OBJECT_LEFT", eid, label=ent.label)
                    self.log(obs, f"{name} left {at_zone(obs.zone)}", eid, name)
            if ent.label in REMOVABLE:
                self.misses[eid] = 0

            moved = False
            # Entries and exits come from the action, not from mere presence: a car parked
            # since last night has not "entered" today.
            if ent.kind in ("vehicle", "person"):
                # Something seen for the first time moving at the gate is arriving, even if the
                # description says "rolling through" rather than "entering".
                arriving = o.action == "entering" or (is_new and o.action == "moving" and obs.zone == "main_gate")
                if arriving and not ent.on_site and obs.zone in ENTER_ZONES:
                    ent.on_site = True
                    ent.entries.append(obs.ts)
                    self.emit(obs, "ENTER", eid, count=len(ent.entries))
                    self.log(obs, f"{name} entered through the {zone_name(obs.zone)}", eid, name)
                    moved = True
                elif o.action == "leaving" and ent.on_site:
                    ent.on_site = False
                    ent.exits.append(obs.ts)
                    self.emit(obs, "EXIT", eid, count=len(ent.exits))
                    self.log(obs, f"{name} left through the {zone_name(obs.zone)}", eid, name)
                    moved = True
                elif is_new and obs.zone != "street":
                    ent.on_site = True  # first seen already inside, e.g. parked overnight

            key = (obs.mission_id, eid, obs.zone)
            if key not in self.seen_in_mission:
                self.seen_in_mission.add(key)
                if ent.kind != "object" or ent.label in REMOVABLE:
                    self.emit(obs, "ZONE_SIGHTING", eid, action=o.action, label=ent.label)
                    if ent.kind != "object" and not moved:  # an entry/exit line already says where
                        what = f"back {at_zone(obs.zone)}, {back}" if back else f"spotted {at_zone(obs.zone)}"
                        self.log(obs, f"{name}{held} {what}", eid, name)
                if ent.kind == "hazard":
                    self.emit(obs, "HAZARD", eid, label=ent.label)

            if o.state:
                prev = self.gate_state.get(eid)
                self.gate_state[eid] = o.state
                if (obs.mission_id, eid, "state") not in self.seen_in_mission:
                    self.seen_in_mission.add((obs.mission_id, eid, "state"))
                    self.emit(obs, "STATE_OBSERVED", eid, state=o.state, label=ent.label)
                if prev and prev != o.state:
                    self.emit(obs, "STATE_CHANGE", eid, state=o.state, previous=prev, label=ent.label)
                    self.log(obs, f"{name.capitalize()} {o.state}", eid, name.capitalize())

            if ent.kind in ("person", "animal", "vehicle"):
                self._dwell(obs, eid, name)
            if ent.kind == "person" and o.action in TAMPER_ACTIONS:
                self._tampering(obs, o, ent, name + held)

        self._carried(obs, ids, carrier_idx, carried_idx)
        self._removals(obs, taken)
        return self.events[start:]

    def _carried(self, obs: Observation, ids: list, carrier_idx, carried_idx: list[int]):
        """A parcel in someone's hands: one CARRIED event per parcel, naming who has it. If that person is
        not a resident it also counts as removed, straight away, instead of two empty looks later."""
        carrier = ids[carrier_idx] if carrier_idx is not None else None
        for idx in carried_idx:
            ent = self.mem.entities.get(ids[idx] or "")
            if not ent or not carrier or ent.carried_by:
                continue
            person = self.mem.entities[carrier]
            ent.carried_by, was_on_site, ent.on_site = carrier, ent.on_site, False
            self.emit(obs, "CARRIED", ent.entity_id, carrier=carrier, label=ent.label)
            self.log(obs, f"{self.mem.display_name(ent)} carried by {self.mem.display_name(person).lower()} "
                          f"{at_zone(obs.zone)}", ent.entity_id, self.mem.display_name(ent))
            if was_on_site and not person.known:
                self.emit(obs, "OBJECT_REMOVED", ent.entity_id, frame_ids=[ent.sightings[0], obs.frame_id],
                          label=ent.label, carrier=carrier)

    def _returned(self, obs: Observation, ent, is_new: bool) -> str:
        """An unknown person with an open incident, back after 10+ min away: emit RETURN_AFTER_ALERT
        (before the sighting events, so the rules see the return first). Returns the log wording."""
        if is_new or ent.kind != "person" or ent.known or ent.expected or not self.prior_incident:
            return ""
        track = self.mem.track.get(ent.entity_id, [])
        if len(track) < 2 or track[-1][0] - track[-2][0] < RETURN_GAP_S:
            return ""
        prior = self.prior_incident(ent.entity_id, obs.sec)
        if prior is None:
            return ""
        gap = gap_text(obs.sec - track[-2][0])
        police = any(s.get("step") == "recommend" for s in prior.thread)
        self.emit(obs, "RETURN_AFTER_ALERT", ent.entity_id, prior=prior.alert_id, prior_severity=prior.severity,
                  gap=gap, prior_desc="police-recommended incident" if police else f"{prior.severity} incident",
                  police_advice="police were already advised then, so call them now" if police
                  else "call the police if they try to get in")
        return f"{gap} after incident {prior.alert_id}"

    def _tampering(self, obs: Observation, o, ent, who: str):
        """Hands on a gate, door, fence or lock. Climbing a fence in a restricted zone is already intrusion,
        so climbing only counts here at the front (gate, door)."""
        text = obs.raw_description.lower()
        fixture = next((f for f in FIXTURES if f in text or f in obs.zone), None)
        if not fixture or (o.action == "climbing" and obs.zone.startswith("perimeter")):
            return
        key = (obs.mission_id, ent.entity_id, "tamper")
        if key in self.seen_in_mission:
            return
        self.seen_in_mission.add(key)
        thing = zone_name(obs.zone) if fixture in obs.zone.replace("_", " ") else fixture
        if "latch" in text:
            thing += " latch"
        verb = "climbing" if o.action == "climbing" else "trying"
        self.emit(obs, "TAMPERING", ent.entity_id, target=thing, action=o.action)
        self.log(obs, f"{who} {verb} the {thing}", ent.entity_id, self.mem.display_name(ent))

    def _dwell(self, obs: Observation, eid: str, name: str):
        st = self.stay.get(eid)
        if st is None or st["zone"] != obs.zone or obs.sec - st["last"] > DWELL_GAP_S:
            st = self.stay[eid] = {"zone": obs.zone, "since": obs.sec, "last": obs.sec, "dwell_sent": False,
                                   "frames": []}
        st["last"] = obs.sec
        st["frames"] = (st["frames"] + [obs.frame_id])[-12:]
        minutes = (obs.sec - st["since"]) / 60
        if minutes >= DWELL_MIN and not st["dwell_sent"]:
            st["dwell_sent"] = True
            self.emit(obs, "DWELL", eid, frame_ids=st["frames"][::3] + [obs.frame_id], minutes=round(minutes, 1),
                      since=hhmm(st["since"]))

    def _removals(self, obs: Observation, present: set[str]):
        """A parcel that is missing on two clear looks at its zone has been taken."""
        if obs.visibility != "good":
            return
        for ent in self.mem.entities.values():
            if ent.label in REMOVABLE and ent.on_site and obs.zone in ent.zones_visited[-1:] \
                    and ent.entity_id not in present:
                self.misses[ent.entity_id] = self.misses.get(ent.entity_id, 0) + 1
                if self.misses[ent.entity_id] >= 2:
                    ent.on_site = False
                    last = ent.sightings[-1]
                    self.emit(obs, "OBJECT_REMOVED", ent.entity_id, frame_ids=[last, obs.frame_id], label=ent.label)
                    self.log(obs, f"{self.mem.display_name(ent)} no longer {at_zone(obs.zone)}", ent.entity_id,
                             self.mem.display_name(ent))

    def _flight(self, obs: Observation, t: dict):
        for name, on in flight_flags(t).items():
            if on and not self.flags.get(name):
                self.emit(obs, name, zone=None, battery=t["battery_pct"], wind=t["wind_mps"],
                          x=t["x_m"], y=t["y_m"], phase=t["phase"])
            self.flags[name] = on
