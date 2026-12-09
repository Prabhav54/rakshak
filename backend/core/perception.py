"""Perception: frame text -> structured objects.

Primary path: Gemini Flash-Lite with a JSON schema, many frames per request.
Fallback path: a keyword parser. It is also the baseline in the perception experiment.
Identical descriptions repeat a lot on a patrol ("Driveway clear."), so we only send unique texts.
"""
import re
from pathlib import Path

from backend.core.schemas import FrameReading, ObjectObs, PerceptionBatch
from backend.llm.gemini import LLMUnavailable, get_llm

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
BATCH_SIZE = 25

COLORS = ["blue", "white", "red", "grey", "gray", "black", "brown", "yellow", "green", "navy", "silver", "dark"]
VEHICLES = [(r"\bf-?150\b|pickup|\btruck\b", "pickup truck"), (r"\bvan\b", "van"),
            (r"tesla|sedan|hatchback|\bcar\b", "car"), (r"motorbike|scooter", "motorbike")]
ANIMALS = ["deer", "fox", "dog", "cat"]
OBJECTS = [(r"\bbox\b|parcel|package", "package"), (r"plastic bag|\bbag\b", "plastic bag")]
PEOPLE = r"\bperson\b|\bwoman\b|\bman\b|someone|courier|worker|figure|cyclist|hooded"
ACTIONS = [(r"entering|driving in|coming in|rolling through", "entering"),
           (r"leaving|driving out|hurrying out", "leaving"), (r"parked|stopped", "parked"),
           (r"latch|rattling|trying", "tampering"), (r"climbing|on top of", "climbing"),
           (r"crouching", "crouching"), (r"picking up|walking off with|carrying", "picking_up"),
           (r"leaving a box|dropping off", "dropping_off"), (r"skimming|cleaning|watering|tending", "working"),
           (r"passing|driving by|driving slowly|crawling|slowing", "passing"), (r"grazing|wandering", "grazing"),
           (r"standing|lingering|looking at", "standing"), (r"walking|heading|crossing|stepping|trotting", "walking"),
           (r"reversing|moving|pulling", "moving")]


def _first(patterns, text, default="unknown"):
    for pat, value in patterns:
        if re.search(pat, text):
            return value
    return default


def _color_before(text, noun_pattern):
    m = re.search(r"\b(" + "|".join(COLORS) + r")\b[\w\s-]{0,20}?(" + noun_pattern + ")", text)
    return m.group(1) if m else None


def regex_parse(frame_id: str, description: str) -> FrameReading:
    """Keyword parser. Splits on ';' and finds one object per clause."""
    text = description.lower()
    poor = "grainy" in text or "very dark" in text
    objects = []
    for clause in re.split(r";", text):
        clause = re.sub(r"^.*?ir night view:\s*|very dark, grainy ir frame\.\s*|spotlight on:\s*", "", clause)
        conf = 0.6
        if "might be" in clause or "can't tell" in clause:
            objects.append(ObjectObs(label="unknown shape", kind="object", confidence=0.2))
            continue
        if re.search(r"\bsmoke\b|\bfire\b|flames", clause):
            objects.append(ObjectObs(label="smoke", kind="hazard", color=_color_before(clause, "smoke"),
                                     action="unknown", confidence=conf))
            continue
        if "gate" in clause and re.search(r"\bopen\b|closed|\bshut\b", clause) and not re.search(PEOPLE, clause) \
                and not any(re.search(p, clause) for p, _ in VEHICLES):
            state = "open" if re.search(r"\bopen\b", clause) else "closed"
            objects.append(ObjectObs(label="gate", kind="object", state=state, confidence=conf))
            continue
        vehicle = _first(VEHICLES, clause, None)
        # "a woman walking to the car" is about the woman: whichever noun comes first wins.
        person_at = re.search(PEOPLE, clause)
        vehicle_at = min((m.start() for p, _ in VEHICLES if (m := re.search(p, clause))), default=None)
        if vehicle and person_at and person_at.start() < vehicle_at:
            vehicle = None
        if vehicle:
            make = "Ford" if re.search(r"ford|f-?150", clause) else ("Tesla" if "tesla" in clause else None)
            model = "F150" if re.search(r"f-?150", clause) else ("Model 3" if "model 3" in clause else None)
            plate = re.search(r"plate ([a-z0-9 ]+)", clause)
            objects.append(ObjectObs(label=vehicle, kind="vehicle", make=make, model=model,
                                     color=_color_before(clause, r"ford|tesla|f-?150|pickup|truck|van|sedan|car|hatchback"),
                                     plate=plate.group(1).upper().strip() if plate else None,
                                     action=_first(ACTIONS, clause), confidence=conf))
            continue
        animal = next((a for a in ANIMALS if re.search(rf"\b{a}\b", clause)), None)
        if animal:
            objects.append(ObjectObs(label=animal, kind="animal", color=_color_before(clause, animal),
                                     action=_first(ACTIONS, clause), confidence=conf))
            continue
        if re.search(PEOPLE, clause):
            m = re.search(r"in (?:a |an )?((?:" + "|".join(COLORS) + r")[a-z ]*?(?:jacket|hoodie|vest|uniform|sweater|clothes|helmet))", clause)
            label = "cyclist" if "cyclist" in clause else "person"
            objects.append(ObjectObs(label=label, kind="person", clothing=m.group(1) if m else None,
                                     action=_first(ACTIONS, clause), confidence=conf))
            if re.search(r"\bbox\b|parcel", clause) and not re.search(r"picking up|walking off|carrying|leaving with|with a parcel", clause):
                objects.append(ObjectObs(label="package", kind="object", color="brown", action="unknown", confidence=conf))
            continue
        obj = _first(OBJECTS, clause, None)
        if obj:
            objects.append(ObjectObs(label=obj, kind="object", color=_color_before(clause, r"box|parcel|bag|package"),
                                     confidence=conf))
            continue
        if "gate" in clause and re.search(r"closed|shut", clause):
            objects.append(ObjectObs(label="gate", kind="object", state="closed", confidence=conf))
    return FrameReading(frame_id=frame_id, objects=objects, visibility="poor" if poor else "good")


# Fixed parts of the property. The model sometimes lists them ("furniture in place"), but tracking them
# only produces "new object" noise for the reasoner.
SCENERY = {"furniture", "patio furniture", "garden furniture", "chair", "table", "bench", "plant", "tree",
           "hedge", "lawn", "pool", "house", "fence", "wall", "lamp", "light"}


def llm_parse_batch(items: list[tuple[str, str]], prompt_version: str = "v1") -> tuple[list[FrameReading], str]:
    template = (PROMPTS / f"perception_{prompt_version}.md").read_text()
    listing = "\n".join(f"[{fid}] {desc}" for fid, desc in items)
    batch, model, _ = get_llm().complete_json("perception", template.replace("{frames}", listing), PerceptionBatch,
                                              chain="fast")
    by_id = {r.frame_id: r for r in batch.frames}
    for r in batch.frames:
        r.objects = [o for o in r.objects if o.label.lower() not in SCENERY]
    # Anything the model skipped falls back to the parser instead of silently disappearing.
    return [by_id.get(fid) or regex_parse(fid, desc) for fid, desc in items], model


def perceive_texts(descriptions: list[str], use_llm: bool = True, prompt_version: str = "v1") -> dict[str, tuple[FrameReading, str]]:
    """Map each unique description to (reading, who_parsed_it)."""
    unique = list(dict.fromkeys(descriptions))
    out: dict[str, tuple[FrameReading, str]] = {}
    if use_llm:
        for i in range(0, len(unique), BATCH_SIZE):
            chunk = unique[i:i + BATCH_SIZE]
            items = [(f"t{j}", d) for j, d in enumerate(chunk)]
            try:
                readings, model = llm_parse_batch(items, prompt_version)
                for (_, desc), r in zip(items, readings):
                    out[desc] = (r, model)
            except (LLMUnavailable, ValueError) as e:
                print(f"  perception: LLM failed for batch {i // BATCH_SIZE} ({e}); using regex parser")
    for desc in unique:
        if desc not in out:
            out[desc] = (regex_parse("x", desc), "regex")
    return out
