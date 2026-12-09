"""Build the frame index: one SQLite file with every frame, object, entity, event, alert and log line.

    python -m backend.index.build            # all processed scenarios + videos

Search has two layers:
- FTS5 full-text over each frame's description plus its detected objects ("truck" finds "F-150")
- MiniLM sentence embeddings (run locally, no API) for meaning-based search ("someone taking a parcel")

SQLite + numpy is plenty for a few thousand frames. At fleet scale this becomes Postgres/pgvector or
a vector DB with time partitioning; see docs/DECISIONS.md.
"""
import json
import sqlite3
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
DB_PATH = ROOT / "data" / "index" / "rakshak.sqlite"
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

SCHEMA = """
CREATE TABLE frames (frame_id TEXT PRIMARY KEY, scenario TEXT, ts TEXT, sec INT, mission_id TEXT, parent_mission TEXT,
  zone TEXT, description TEXT, lighting TEXT, visibility TEXT, phase TEXT, battery REAL, wind REAL, gps_ok INT,
  x REAL, y REAL, source TEXT, image TEXT, objects_text TEXT);
CREATE INDEX frames_time ON frames(scenario, sec);
CREATE TABLE observations (frame_id TEXT, scenario TEXT, sec INT, zone TEXT, label TEXT, kind TEXT, color TEXT,
  make TEXT, model TEXT, clothing TEXT, plate TEXT, action TEXT, state TEXT, confidence REAL, entity_id TEXT);
CREATE INDEX obs_label ON observations(scenario, label);
CREATE INDEX obs_entity ON observations(scenario, entity_id);
CREATE TABLE entities (scenario TEXT, entity_id TEXT, kind TEXT, label TEXT, name TEXT, known_as TEXT, expected TEXT,
  first_seen TEXT, last_seen TEXT, sightings INT, entries INT, exits INT, zones TEXT, data TEXT);
CREATE TABLE events (scenario TEXT, event_id TEXT, ts TEXT, sec INT, type TEXT, entity_id TEXT, zone TEXT,
  frame_ids TEXT, details TEXT);
CREATE TABLE alerts (scenario TEXT, alert_id TEXT, ts TEXT, sec INT, kind TEXT, severity TEXT, category TEXT,
  source TEXT, rule_id TEXT, zone TEXT, message TEXT, evidence TEXT, entity_ids TEXT, confidence REAL,
  recommendation TEXT);
CREATE TABLE logs (scenario TEXT, ts TEXT, sec INT, text TEXT, entity_id TEXT, frame_id TEXT);
CREATE TABLE summaries (scenario TEXT, level TEXT, key TEXT, from_t TEXT, to_t TEXT, text TEXT);
CREATE TABLE vectors (frame_id TEXT PRIMARY KEY, scenario TEXT, kind TEXT, vec BLOB);
CREATE VIRTUAL TABLE frames_fts USING fts5(frame_id UNINDEXED, scenario UNINDEXED, body, tokenize='porter');
"""


def objects_text(objs: list[dict]) -> str:
    parts = []
    for o in objs:
        attrs = [o.get(k) for k in ("color", "make", "model", "clothing", "plate", "state")]
        parts.append(" ".join(str(a) for a in [*attrs, o["label"], o["kind"], o.get("action")] if a))
    return "; ".join(parts)


def load_scenario(db: sqlite3.Connection, name: str, folder: Path):
    j = lambda f: json.loads((folder / f"{f}.json").read_text())
    frames, observations = j("frames"), {o["frame_id"]: o for o in j("observations")}
    source = "video" if name.startswith("video") else "scripted"
    for f in frames:
        t = f["telemetry"]
        obs = observations[f["frame_id"]]
        db.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            f["frame_id"], name, f["ts"], f["sec"], f["mission_id"], f.get("parent_mission"), f["zone"],
            f["description"], f["lighting"], f["visibility"], t["phase"], t["battery_pct"], t["wind_mps"],
            int(t["gps_ok"]), t["x_m"], t["y_m"], source, f.get("image"), objects_text(obs["objects"])))
        db.execute("INSERT INTO frames_fts VALUES (?,?,?)", (
            f["frame_id"], name, f"{f['description']} {objects_text(obs['objects'])} {f['zone'].replace('_', ' ')}"))
        ids = obs.get("entity_ids") or [None] * len(obs["objects"])
        for o, eid in zip(obs["objects"], ids):
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                f["frame_id"], name, f["sec"], f["zone"], o["label"].lower(), o["kind"], o.get("color"), o.get("make"),
                o.get("model"), o.get("clothing"), o.get("plate"), o.get("action"), o.get("state"), o["confidence"], eid))
    for e in j("entities"):
        db.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            name, e["entity_id"], e["kind"], e["label"], e["name"], e.get("known_as"), e.get("expected"), e["first_seen"],
            e["last_seen"], len(e["sightings"]), len(e["entries"]), len(e["exits"]), json.dumps(e["zones_visited"]),
            json.dumps(e)))
    for e in j("events"):
        db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)", (
            name, e["event_id"], e["ts"], e["sec"], e["type"], e["entity_id"], e["zone"], json.dumps(e["frame_ids"]),
            json.dumps(e["details"])))
    for a in j("alerts"):
        db.execute("INSERT INTO alerts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            name, a["alert_id"], a["ts"], a["sec"], a["kind"], a["severity"], a["category"], a["source"], a["rule_id"],
            a["zone"], a["message"], json.dumps(a["evidence_frame_ids"]), json.dumps(a["entity_ids"]),
            a["confidence"], a["recommendation"]))
    for l in j("logs"):
        db.execute("INSERT INTO logs VALUES (?,?,?,?,?,?)", (name, l["ts"], l["sec"], l["text"], l["entity_id"], l["frame_id"]))
    s = j("summaries")
    for w in s["windows"]:
        db.execute("INSERT INTO summaries VALUES (?,?,?,?,?,?)", (name, "window", w["from"], w["from"], w["to"], w["text"]))
    for m in s["missions"]:
        db.execute("INSERT INTO summaries VALUES (?,?,?,?,?,?)", (name, "mission", m["mission_id"], m["from"], m["to"], m["text"]))
    if s["day"].get("one_sentence"):
        db.execute("INSERT INTO summaries VALUES (?,?,?,?,?,?)", (name, "day", name, "", "", s["day"]["digest"]))
        db.execute("INSERT INTO summaries VALUES (?,?,?,?,?,?)", (name, "one_sentence", name, "", "", s["day"]["one_sentence"]))
    return frames, observations


def embed_texts(texts: list[str]) -> np.ndarray:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(EMBED_MODEL)
    return model.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)


def build(scenarios: list[str] | None = None) -> Path:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    names = scenarios or sorted(p.name for p in PROCESSED.iterdir() if (p / "frames.json").exists())
    to_embed = []
    for name in names:
        frames, observations = load_scenario(db, name, PROCESSED / name)
        for f in frames:
            to_embed.append((f["frame_id"], name, f"{f['description']} | {objects_text(observations[f['frame_id']]['objects'])}"))
        print(f"indexed {name}: {len(frames)} frames")
    # Many frames share the same text, so embed each unique text once.
    unique = list(dict.fromkeys(t for _, _, t in to_embed))
    vecs = dict(zip(unique, embed_texts(unique)))
    db.executemany("INSERT INTO vectors VALUES (?,?,?,?)",
                   [(fid, name, "text", vecs[t].tobytes()) for fid, name, t in to_embed])
    clip = ROOT / "data" / "processed" / "clip_vectors.json"
    if clip.exists():
        for row in json.loads(clip.read_text()):
            db.execute("INSERT OR REPLACE INTO vectors VALUES (?,?,?,?)",
                       (row["frame_id"] + "#clip", row["scenario"], "clip", np.array(row["vec"], np.float32).tobytes()))
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"embedded {len(unique)} unique texts -> {DB_PATH}")
    return DB_PATH


if __name__ == "__main__":
    build()
