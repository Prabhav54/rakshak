"""Shapes the processed files into what the dashboard pages read.

Used by the API and by scripts/build_snapshot.py, so the live site and the offline snapshot
always return the same JSON.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"


def load(scenario: str, name: str):
    return json.loads((PROCESSED / scenario / f"{name}.json").read_text())


def object_text(o: dict) -> str:
    words = [o.get("color"), o.get("make"), o.get("model"), o.get("label")]
    text = " ".join(w for w in words if w)
    if o.get("clothing"):
        text += f" in {o['clothing']}"
    if o.get("action") and o["action"] != "unknown":
        text += f", {o['action']}"
    if o.get("state"):
        text += f" ({o['state']})"
    return text


def timeline(scenario: str) -> list[dict]:
    """One compact row per frame for the replay, the drawer and the offline search."""
    obs = {o["frame_id"]: o for o in load(scenario, "observations")}
    rows = []
    for f in load(scenario, "frames"):
        t = f["telemetry"]
        o = obs.get(f["frame_id"], {})
        objects = o.get("objects", [])
        rows.append({
            "id": f["frame_id"], "s": f["sec"], "m": f["mission_id"], "z": f["zone"], "d": f["description"],
            "x": t["x_m"], "y": t["y_m"], "h": t["heading_deg"], "b": t["battery_pct"], "w": t["wind_mps"],
            "p": t["phase"], "g": t["gps_ok"], "img": f.get("image"),
            "o": "; ".join(object_text(x) for x in objects),
            "e": o.get("entity_ids") or [],
        })
    return rows


def scenarios() -> list[dict]:
    out = []
    for p in sorted(PROCESSED.iterdir()):
        if (p / "meta.json").exists():
            meta = json.loads((p / "meta.json").read_text())
            day = json.loads((p / "summaries.json").read_text())["day"]
            out.append({"id": p.name, **meta, "one_sentence": day.get("one_sentence", "")})
    return out


def extras(scenario: str) -> dict:
    return {k: load(scenario, k) for k in ("actions", "decisions", "reasoner_trace", "meta")}


VIDEOS = ("video_bay", "video_oakpark")


def video(name: str = "video_bay") -> dict:
    meta = load(name, "meta")
    obs = {o["frame_id"]: o for o in load(name, "observations")}
    summary = load(name, "summaries")["day"]
    fps = meta.get("fps", 1)
    frames = []
    for i, f in enumerate(load(name, "frames")):
        o = obs[f["frame_id"]]
        c = f.get("cascade", {})
        sent = o.get("perceived_by") == "vlm"
        frames.append({
            "frame_id": f["frame_id"], "t": round(i / fps, 2), "sec": f["sec"],
            "img": f.get("image"), "sent_to_vlm": sent, "reason": c.get("why", ""),
            "description": f["description"] if sent else None, "entity_ids": [e for e in o.get("entity_ids", []) if e],
            "objects": "; ".join(object_text(x) for x in o["objects"]), "detr": f.get("detector"),
        })
    objects = sorted(meta.get("object_counts", {}), key=lambda k: -meta["object_counts"][k])
    out = {
        "name": name, "source": meta.get("source", ""), "site": meta.get("site", ""), "fps": fps,
        "duration_s": round(len(frames) / fps, 1), "frames": frames, "video": meta.get("video"),
        "summary": {"one_sentence": summary.get("one_sentence", ""), "summary": summary.get("digest", ""),
                    "objects": objects, "model": summary.get("model", "")} if summary.get("one_sentence") else None,
        "stats": {"extracted": meta["frames_in"], "sent_to_vlm": meta["cascade_sent"],
                  "calls_saved_pct": meta["calls_saved_pct"], "vlm_model": ", ".join(meta.get("vlm_models", []))},
        "others": [v for v in VIDEOS if v != name and (PROCESSED / v / "meta.json").exists()],
    }
    if (PROCESSED / name / "overlay.json").exists():  # tracked clips: boxes, entities, log, alerts
        out |= {"overlay": load(name, "overlay"), "entities": load(name, "entities"), "logs": load(name, "logs"),
                "alerts": load(name, "alerts"), "events": load(name, "events"),
                "experiment": meta.get("experiment", {})}
    return out