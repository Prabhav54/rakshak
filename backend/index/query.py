"""Query the frame index by time, object, zone, entity or free text.

`parse_question` turns plain requests like "show all truck events" or "people at the gate after 22:00"
into filters with simple keyword rules; no LLM needed for the common cases.
Results come back two ways: raw frames, and "episodes" (consecutive frames of the same thing in the
same place collapsed into one row), which is what a person actually wants to read.
"""
import json
import os
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

import numpy as np

from backend.core.clock import hhmm, to_sec
from backend.llm.gemini import EMBED_DIM, LLMUnavailable, get_llm

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("INDEX_PATH", ROOT / "data" / "index" / "rakshak.sqlite"))

SYNONYMS = {
    "truck": ["pickup truck", "truck", "pickup"], "pickup": ["pickup truck", "truck", "pickup"],
    "f150": ["pickup truck"], "f-150": ["pickup truck"],
    "car": ["car", "sedan", "hatchback", "suv"], "sedan": ["car", "sedan"], "van": ["van"],
    "vehicle": ["pickup truck", "truck", "car", "sedan", "van", "hatchback", "suv", "motorbike"],
    "person": ["person", "man", "woman", "cyclist", "worker", "courier"], "people": None, "someone": None,
    "animal": ["deer", "fox", "dog", "cat"], "deer": ["deer"], "fox": ["fox"], "dog": ["dog"],
    "package": ["package", "parcel", "box"], "parcel": None, "box": None,
    "smoke": ["smoke", "fire"], "fire": None, "gate": ["gate"], "bag": ["plastic bag"], "cyclist": ["cyclist"],
}
SYNONYMS["people"] = SYNONYMS["someone"] = SYNONYMS["person"]
SYNONYMS["parcel"] = SYNONYMS["box"] = SYNONYMS["package"]
SYNONYMS["fire"] = SYNONYMS["smoke"]
KIND_WORDS = {"vehicle": "vehicle", "vehicles": "vehicle", "animal": "animal", "animals": "animal",
              "person": "person", "people": "person", "persons": "person"}
ZONE_WORDS = {"gate": "main_gate", "main gate": "main_gate", "street": "street", "road": "street",
              "driveway": "driveway", "garage": "garage", "porch": "front_porch", "front door": "front_porch",
              "lawn": "front_lawn", "pool": "pool", "backyard": "backyard", "back yard": "backyard",
              "north fence": "perimeter_fence_north", "south fence": "perimeter_fence_south",
              "east fence": "perimeter_fence_east", "west fence": "perimeter_fence_west", "dock": "dock"}


def connect() -> sqlite3.Connection:
    # Opened read-only: the deployed code folder can't be written to.
    db = sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def parse_question(q: str) -> dict:
    s = q.lower().strip()
    f: dict = {}
    if m := re.search(r"between (\d{1,2}[:.]\d{2}) and (\d{1,2}[:.]\d{2})", s):
        f["start"], f["end"] = m.group(1).replace(".", ":"), m.group(2).replace(".", ":")
    else:
        if m := re.search(r"(?:after|since|from) (\d{1,2}[:.]\d{2})", s):
            f["start"] = m.group(1).replace(".", ":")
        if m := re.search(r"(?:before|until|till) (\d{1,2}[:.]\d{2})", s):
            f["end"] = m.group(1).replace(".", ":")
        if m := re.search(r"\bat (\d{1,2}[:.]\d{2})", s):
            t = to_sec(m.group(1).replace(".", ":"))
            f["start"], f["end"] = hhmm(max(0, t - 300)), hhmm(min(86399, t + 300))
    if "night" in s or "midnight" in s:
        f.setdefault("night", True)
    if m := re.search(r"\b([pvaoh]-\d{3})\b", s):
        f["entity"] = m.group(1).upper()
    for word in sorted(ZONE_WORDS, key=len, reverse=True):
        if re.search(rf"\b{word}\b", s) and not (word == "gate" and re.search(r"\bgate (open|closed|state)", s)):
            f["zone"] = ZONE_WORDS[word]
            break
    for word, labels in SYNONYMS.items():
        if re.search(rf"\b{re.escape(word)}s?\b", s) and not (word == "gate" and "zone" in f):
            f["labels"] = labels
            f["object"] = word
            break
    for word, kind in KIND_WORDS.items():
        if re.search(rf"\b{word}\b", s) and word not in ("person", "people", "persons") and "labels" not in f:
            f["kind"] = kind
    if not any(k in f for k in ("labels", "kind", "zone", "entity", "start", "end", "night")):
        f["text"] = re.sub(r"^(show|find|list|search)( me)?( all)?\s*", "", s)
    return f


def search(scenario: str, start: str | None = None, end: str | None = None, labels: list[str] | None = None,
           kind: str | None = None, zone: str | None = None, entity: str | None = None, text: str | None = None,
           night: bool = False, limit: int = 300, **_) -> list[dict]:
    db = connect()
    where, args = ["f.scenario = ?"], [scenario]
    join = ""
    if labels or kind or entity:
        join = "JOIN observations o ON o.frame_id = f.frame_id"
        if labels:
            where.append(f"o.label IN ({','.join('?' * len(labels))})")
            args += labels
        if kind:
            where.append("o.kind = ?")
            args.append(kind)
        if entity:
            where.append("o.entity_id = ?")
            args.append(entity)
    if start:
        where.append("f.sec >= ?")
        args.append(to_sec(start))
    if end:
        where.append("f.sec < ?")
        args.append(to_sec(end))
    if night:
        where.append("(f.sec < 23400 OR f.sec >= 66600)")
    if zone:
        where.append("f.zone = ?")
        args.append(zone)
    if text:
        ids = [r["frame_id"] for r in db.execute(
            "SELECT frame_id FROM frames_fts WHERE frames_fts MATCH ? AND scenario = ? LIMIT 2000",
            (fts_query(text), scenario))]
        if not ids:
            return []
        where.append(f"f.frame_id IN ({','.join('?' * len(ids))})")
        args += ids
    sql = (f"SELECT DISTINCT f.*, (SELECT group_concat(DISTINCT entity_id) FROM observations x "
           f"WHERE x.frame_id = f.frame_id) AS entity_ids FROM frames f {join} "
           f"WHERE {' AND '.join(where)} ORDER BY f.sec LIMIT ?")
    rows = [dict(r) for r in db.execute(sql, (*args, limit))]
    for r in rows:
        r["time"] = hhmm(r["sec"])
    return rows


def fts_query(text: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in {"the", "a", "an", "of", "all", "any", "show", "me"}]
    return " OR ".join(f'"{w}"' for w in words) or '""'


def episodes(rows: list[dict], gap_s: int = 90) -> list[dict]:
    """Collapse consecutive frames of the same movers in the same zone into one readable row.

    Movers are people, vehicles and animals. Fixed objects (O-, e.g. the gate) drifting in and out of
    view don't start a new row; they are added to it.
    """
    out = []
    for r in rows:
        ids = [x for x in (r.get("entity_ids") or "").split(",") if x]
        key = (r["zone"], tuple(sorted(x for x in ids if not x.startswith("O-"))))
        last = out[-1] if out else None
        if last and last["key"] == key and r["sec"] - last["end_sec"] <= gap_s:
            last["end_sec"] = r["sec"]
            last["frames"].append(r["frame_id"])
            last["ids"].update(ids)
            continue
        out.append({"key": key, "start_sec": r["sec"], "end_sec": r["sec"], "zone": r["zone"], "ids": set(ids),
                    "description": r["description"], "frames": [r["frame_id"]], "mission_id": r["mission_id"]})
    for e in out:
        e["from"], e["to"] = hhmm(e["start_sec"]), hhmm(e["end_sec"])
        e["n_frames"] = len(e["frames"])
        e["entity_ids"] = ",".join(sorted(e.pop("ids"))) or None
        del e["key"]
    return out


@lru_cache(maxsize=4)
def _vectors(scenario: str, kind: str):
    db = connect()
    rows = db.execute("SELECT frame_id, vec FROM vectors WHERE scenario = ? AND kind = ?", (scenario, kind)).fetchall()
    if not rows:
        return [], np.zeros((0, EMBED_DIM), np.float32)
    return [r["frame_id"].split("#")[0] for r in rows], np.stack([np.frombuffer(r["vec"], np.float32) for r in rows])


def semantic_search(scenario: str, text: str, k: int = 12) -> list[dict]:
    """Meaning-based search. Frames with identical text get identical scores, so we keep the best
    frame per distinct description to show variety."""
    ids, mat = _vectors(scenario, "text")
    if not ids:
        return []
    try:
        q = get_llm().embed([text.strip().lower()], "RETRIEVAL_QUERY")[0]
    except LLMUnavailable:
        return []  # caller falls back to keyword search
    scores = mat @ q
    db = connect()
    seen, out = set(), []
    for i in np.argsort(-scores):
        row = db.execute("SELECT * FROM frames WHERE frame_id = ?", (ids[i],)).fetchone()
        if row["description"] in seen:
            continue
        seen.add(row["description"])
        r = dict(row)
        r["score"] = round(float(scores[i]), 3)
        r["time"] = hhmm(r["sec"])
        out.append(r)
        if len(out) >= k:
            break
    return out


def ask_index(scenario: str, question: str) -> dict:
    """Entry point for the search box and the agent's query tool."""
    filters = parse_question(question)
    rows = search(scenario, **filters)
    mode = "filters"
    if not rows and "text" in filters:
        rows, mode = semantic_search(scenario, filters["text"]), "semantic"
    return {"question": question, "filters": {k: v for k, v in filters.items() if k != "labels"} |
            ({"labels": filters["labels"]} if "labels" in filters else {}), "mode": mode, "count": len(rows),
            "episodes": episodes(rows) if mode == "filters" else [], "frames": rows[:300]}


def table(scenario: str, name: str) -> list[dict]:
    db = connect()
    rows = [dict(r) for r in db.execute(f"SELECT * FROM {name} WHERE scenario = ? ORDER BY 1, 2", (scenario,))]
    for r in rows:
        for key in ("evidence", "entity_ids", "frame_ids", "details", "zones", "data"):
            if key in r and isinstance(r[key], str) and r[key][:1] in "[{":
                r[key] = json.loads(r[key])
    return rows
