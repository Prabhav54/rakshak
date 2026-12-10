"""Real video as a security feed: tracks -> VLM attributes -> entities -> events -> log -> rules.

    python -m backend.video.scene data/videos/raw/warehouse_bay.mp4 --name video_bay

Steps, cheapest first:
  1. ffmpeg samples 4 frames a second.
  2. DETR (local) finds people and vehicles; track.py links the boxes into tracks T1, T2, ...
  3. Track-based cascade: a frame goes to the VLM only when a stable track appears or disappears, or
     MAX_GAP_S passed. (The old cascade compared raw DETR counts, which jitter from frame to frame.)
  4. The VLM (prompt v3) sees those frames with the numbered boxes drawn on them and returns, per track:
     is it real, what it is, colour, action, zone, and "same as" an earlier number. Per frame it says
     only what changed.
  5. Tracks become entities, then events (first seen, came into view, left view, dwell, loading), log
     lines in the brief's format, and rules from data/video_rules.yaml.
"""
import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from backend.core.clock import hhmmss, iso
from backend.core.memory import Memory
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import Entity, Event, LogLine, Observation, ObjectObs
from backend.llm.gemini import LLMUnavailable, get_llm
from backend.video.process import Clip, cascade, describe, jpeg_bytes, summarise
from backend.video.track import MOVING_PX, Detector, camera_shift, draw_marks, gray, ground_speed, inside_share, link

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
MEDIA = ROOT / "data" / "processed" / "media"
RULES = ROOT / "data" / "video_rules.yaml"
FPS = 4
MAX_GAP_S = 4
VLM_BATCH = 6
DWELL_S = 10
CARGO = ("crate", "pallet", "box", "parcel", "load", "cargo")
START_SEC = 10 * 3600 + 15 * 60  # the clip is treated as recorded at 10:15
ACTIONS = {"parked": "parked", "moving": "moving", "driving past": "passing", "stopping": "moving",
           "loading": "working", "carrying": "carrying", "walking": "walking", "standing": "standing",
           "working": "working"}
ZONE_NAMES = {"loading_bay": "loading bay", "warehouse_interior": "warehouse", "street": "street",
              "parking_lane": "parking lane", "sidewalk": "sidewalk", "roof": "roof"}


class TrackReading(BaseModel):
    track_id: str
    real: bool = True
    kind: str = "vehicle"
    label: str = ""
    color: str | None = None
    clothing: str | None = None
    action: str = "unknown"
    zone: str = "street"
    position: str = ""
    same_as: str | None = None


class FrameV3(BaseModel):
    frame_id: str
    changes: str
    tracks: list[TrackReading]
    visibility: str = "good"


class BatchV3(BaseModel):
    frames: list[FrameV3]


def track_cascade(n: int, tracks, max_gap: int) -> list[dict]:
    """Send a frame when a stable track starts or ends (the scene really changed), or after max_gap frames."""
    starts = {t.first for t in tracks}
    ends = {t.last + 1 for t in tracks if t.last + 1 < n}
    out, last = [], None
    for i in range(n):
        why = None
        if last is None:
            why = "first frame"
        elif i in starts:
            why = "a tracked object came into view"
        elif i in ends:
            why = "a tracked object left view"
        elif i - last >= max_gap:
            why = f"{max_gap // FPS}s since last description"
        out.append({"send": why is not None, "why": why or "no tracked change"})
        if why:
            last = i
    return out


def web_video(src: Path, dst: Path):
    import imageio_ffmpeg
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-an",
                    "-vf", "scale=960:-2,fps=30", "-c:v", "libx264", "-crf", "30", "-preset", "slow",
                    "-movflags", "+faststart", str(dst)], check=True)


def extract(video: Path, out_dir: Path, fps: int) -> list[Path]:
    import imageio_ffmpeg
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("f*.jpg"):
        old.unlink()
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video), "-vf",
                    f"fps={fps},scale=640:-2", "-q:v", "4", str(out_dir / "f%04d.jpg")], check=True)
    return sorted(out_dir.glob("f*.jpg"))


def run(video: Path, name: str, site: str, source_note: str, compare_v2: bool = True):
    folder = MEDIA / name
    paths = extract(video, folder, FPS)
    n = len(paths)
    ids = [f"{name}-{i + 1:04d}" for i in range(n)]
    web_video(video, folder / "clip.mp4")
    print(f"{n} frames at {FPS} fps")

    det = Detector()
    detections = [det.boxes(p) for p in paths]
    grays = [gray(p) for p in paths]
    shifts = [(0.0, 0.0)] + [camera_shift(grays[i - 1], grays[i]) for i in range(1, n)]
    tracks = link(detections, shifts)
    print(f"{sum(len(d) for d in detections)} boxes -> {len(tracks)} tracks")

    # Old cascade (raw counts + CLIP) vs the track-based one, on the same frames.
    counts = [dict(Counter(d["label"] for d in ds)) for ds in detections]
    old = cascade(paths, counts, Clip().image_vecs(paths))
    new = track_cascade(n, tracks, MAX_GAP_S * FPS)
    send = [i for i, d in enumerate(new) if d["send"]]
    print(f"cascade: old sends {sum(d['send'] for d in old)}, track-based sends {len(send)} of {n}")

    marked = [draw_marks(paths[i], tracks, i, folder / "marked" / paths[i].name) for i in range(n)]
    template = (PROMPTS / "vlm_frame_v3.md").read_text()
    readings: dict[int, FrameV3] = {}
    models, previous = set(), "(first frame)"
    for b in range(0, len(send), VLM_BATCH):
        chunk = send[b:b + VLM_BATCH]
        prompt = (template.replace("{site}", site).replace("{ids}", ", ".join(ids[i] for i in chunk))
                  .replace("{previous}", previous))
        try:
            batch, model, _ = get_llm().complete_json("vlm_v3", prompt, BatchV3, chain="fast",
                                                      images=[jpeg_bytes(marked[i]) for i in chunk])
        except (LLMUnavailable, ValueError) as e:
            print("  VLM batch failed:", str(e)[:150])
            continue
        models.add(model)
        by_id = {r.frame_id: r for r in batch.frames}
        for i in chunk:
            if ids[i] in by_id:
                readings[i] = by_id[ids[i]]
                if by_id[ids[i]].changes != "No change.":
                    previous = by_id[ids[i]].changes

    v2 = {}
    if compare_v2:  # the same frames, unmarked, with the older whole-scene prompt
        for b in range(0, len(send), VLM_BATCH):
            chunk = send[b:b + VLM_BATCH]
            try:
                batch, _, _ = describe([paths[i] for i in chunk], [ids[i] for i in chunk], "v2")
                v2.update({i: r for i in chunk for r in batch.frames if r.frame_id == ids[i]})
            except (LLMUnavailable, ValueError) as e:
                print("  v2 batch failed:", str(e)[:150])

    # ---- tracks -> entities ----------------------------------------------------------------------
    # Two things are measured from the boxes instead of taken from the VLM (both were wrong on the first
    # run, found by checking the clip by hand): a car whose box moves on the ground after removing the
    # camera's motion is driving, even if the VLM said "parked"; and a person whose box sits inside a
    # vehicle's box is its driver, not a pedestrian standing next to it.
    speed = {t.track_id: ground_speed(t, shifts) for t in tracks}
    vehicles = [t for t in tracks if t.kind == "vehicle"]
    driver_of = {}
    for t in tracks:
        if t.kind == "person":
            share, v = inside_share(t, vehicles)
            if v is not None and share >= 0.5:
                driver_of[t.track_id] = v.track_id
    vehicle_word = Counter()
    for r in readings.values():
        for tr in r.tracks:
            if tr.track_id in driver_of.values() and tr.real:
                vehicle_word[(tr.track_id, tr.label.lower())] += 1
    for i, r in readings.items():
        fixed = []
        for tr in r.tracks:
            if speed.get(tr.track_id, 0) >= MOVING_PX and tr.kind == "vehicle" and tr.action in ("parked", "stopping", "standing", "unknown"):
                tr = tr.model_copy(update={"action": "driving past"})
            if tr.track_id in driver_of:
                words = [w for (vid, w), _ in vehicle_word.most_common() if vid == driver_of[tr.track_id]]
                tr = tr.model_copy(update={"label": f"{words[0] if words else 'vehicle'} driver", "action": "working",
                                           "same_as": None})
            fixed.append(tr)
        r.tracks = fixed
    per_track: dict[str, list[tuple[int, TrackReading]]] = {}
    for i, r in readings.items():
        for tr in r.tracks:
            per_track.setdefault(tr.track_id, []).append((i, tr))

    def vote(values):
        values = [v for v in values if v]
        return Counter(values).most_common(1)[0][0] if values else None

    alias = {}
    for t in tracks:
        rs = [tr for _, tr in per_track.get(t.track_id, [])]
        same = vote([tr.same_as for tr in rs])
        if same and same != t.track_id and any(x.track_id == same and x.first < t.first for x in tracks):
            alias[t.track_id] = same
    root = lambda tid: root(alias[tid]) if tid in alias else tid  # noqa: E731

    # A label the VLM never gives to two boxes in the same frame (the flatbed truck, the forklift) is one
    # physical thing, so all its tracks are one entity. Parked white cars appear side by side and stay apart.
    label_of = {t.track_id: (vote([tr.label.lower() for _, tr in per_track.get(t.track_id, [])]) or "") for t in tracks}
    together = Counter()
    for i, r in readings.items():
        for lbl, k in Counter(label_of.get(tr.track_id, "") for tr in r.tracks if tr.real).items():
            together[lbl] = max(together[lbl], k)
    for t in tracks:
        lbl = label_of[t.track_id]
        if not lbl or together[lbl] != 1 or root(t.track_id) != t.track_id:
            continue
        earlier = [x for x in tracks if label_of[x.track_id] == lbl and x.first < t.first and root(x.track_id) != t.track_id]
        if earlier:
            alias[t.track_id] = root(earlier[0].track_id)

    mem = Memory()
    groups: dict[str, list] = {}
    for t in tracks:
        groups.setdefault(root(t.track_id), []).append(t)

    # Parked cars along the kerb drift in and out of view as the drone pans, and each pass gives new tracks
    # (11 "white car" entities on the first run). We cannot tell which fragment is which car, so they become
    # one entity, the row of parked cars, counted by the most seen at once (a lower bound, not a guess).
    def parked_car(members):
        rs = [tr for t in members for _, tr in per_track.get(t.track_id, [])]
        return rs and all(tr.real for tr in rs) and "car" in (vote([tr.label.lower() for tr in rs]) or "") \
            and all(tr.action == "parked" for tr in rs)
    parked = [g for g, members in groups.items() if parked_car(members)]
    if len(parked) > 1:
        groups[parked[0]] = [t for g in parked for t in groups.pop(g)]
    parked_gid = parked[0] if parked else None
    parked_tracks = {t.track_id for t in groups.get(parked_gid, [])}
    most_parked = max((sum(tr.track_id in parked_tracks for tr in r.tracks) for r in readings.values()), default=0)
    entity_of, rejected, info = {}, [], {}
    counters = {"person": 0, "vehicle": 0, "object": 0}
    for gid, members in sorted(groups.items(), key=lambda g: min(t.first for t in g[1])):
        rs = [tr for t in members for _, tr in per_track.get(t.track_id, [])]
        if not rs:
            continue  # never seen on a described frame: nothing reliable to say about it
        if sum(not tr.real for tr in rs) > len(rs) / 2:
            rejected.append({"tracks": [t.track_id for t in members], "said": vote([tr.label for tr in rs])})
            continue
        kind = vote([tr.kind for tr in rs]) or members[0].kind
        kind = kind if kind in counters else members[0].kind
        label = vote([tr.label for tr in rs]) or members[0].label
        if gid == parked_gid:
            label = "row of parked cars"
        if any(w in label.lower() for w in CARGO):
            kind = "object"
        counters[kind] += 1
        eid = f"{ {'person': 'P', 'vehicle': 'V', 'object': 'O'}[kind]}-{counters[kind]:03d}"
        frames_seen = sorted({i for t in members for i in t.boxes})
        zones = [tr.zone for tr in rs]
        sig = {k: v for k, v in {"color": vote([tr.color for tr in rs]),
                                   "clothing": vote([tr.clothing for tr in rs])}.items() if v}
        if gid == parked_gid:
            sig = {"most_in_view": most_parked, "tracks": len(members)}
        ent = Entity(entity_id=eid, kind=kind, label=label, signature=sig,
                     first_seen=iso("2026-12-08", START_SEC + frames_seen[0] // FPS),
                     last_seen=iso("2026-12-08", START_SEC + frames_seen[-1] // FPS),
                     sightings=[ids[i] for i in frames_seen], zones_visited=list(dict.fromkeys(zones)),
                     notes=f"tracks {', '.join(t.track_id for t in members)}")
        if all(t.track_id in driver_of for t in members):
            ent.known_as = label  # a role seen in the boxes ("forklift driver"), not an allowlist match
        mem.entities[eid] = ent
        for t in members:
            entity_of[t.track_id] = eid
        info[eid] = {"frames": frames_seen, "readings": sorted(((i, tr) for t in members
                                                                 for i, tr in per_track.get(t.track_id, [])),
                                                                key=lambda x: x[0])}

    # ---- events and log lines ----------------------------------------------------------------------
    events: list[Event] = []
    logs: list[LogLine] = []

    def emit(i, type_, eid, zone, **details):
        ev = Event(event_id=f"E-{len(events) + 1:04d}", ts=iso("2026-12-08", START_SEC + i // FPS),
                   sec=START_SEC + i // FPS, type=type_, entity_id=eid, zone=zone, frame_ids=[ids[i]], details=details)
        events.append(ev)
        return ev

    def log(i, text, eid):
        sec = START_SEC + i // FPS
        logs.append(LogLine(ts=iso("2026-12-08", sec), sec=sec, text=f"{text}, {hhmmss(sec)}.", entity_id=eid,
                            frame_id=ids[i]))

    def where(zone):
        return ZONE_NAMES.get(zone, zone)

    def steady_zones(readings_):
        """Hysteresis on the VLM's zone: a new zone counts only once two readings in a row agree on it,
        so one stray 'roof' answer does not move a car onto the roof. The start zone is the majority of
        the first three readings."""
        current = Counter(tr.zone for _, tr in readings_[:3]).most_common(1)[0][0]
        out = []
        for k, (i, tr) in enumerate(readings_):
            if tr.zone != current and k + 1 < len(readings_) and readings_[k + 1][1].zone == tr.zone:
                current = tr.zone
            out.append((i, tr.model_copy(update={"zone": current})))
        return out

    for eid, d in info.items():
        d["readings"] = steady_zones(d["readings"])
        ent = mem.entities[eid]
        ent.zones_visited = list(dict.fromkeys(tr.zone for _, tr in d["readings"]))
        who = mem.display_name(ent) if ent.label != "row of parked cars" else \
            f"Row of parked cars (up to {ent.signature['most_in_view']} in view)"
        first, last = d["frames"][0], d["frames"][-1]
        first_r = d["readings"][0][1]
        moving = lambda tr: tr.action in ("moving", "driving past", "walking")  # noqa: E731
        emit(first, "FIRST_SEEN", eid, first_r.zone, label=ent.label, kind=ent.kind)
        if first > 0 and moving(first_r):
            emit(first, "ENTER", eid, first_r.zone, note="came into view")
            log(first, f"{who} came into view on {where(first_r.zone)}", eid)
        else:
            log(first, f"{who} spotted at {where(first_r.zone)}", eid)
        seen_zones = {first_r.zone}
        still_since, still_zone, dwell_sent = None, None, False
        for i, tr in d["readings"]:
            if tr.zone not in seen_zones:
                seen_zones.add(tr.zone)
                emit(i, "ZONE_SIGHTING", eid, tr.zone, action=tr.action, label=ent.label)
                log(i, f"{who} moved to {where(tr.zone)}", eid)
            if tr.action in ("parked", "stopping", "loading", "standing", "working"):
                if still_zone != tr.zone:
                    still_since, still_zone = i, tr.zone
                if not dwell_sent and (i - still_since) / FPS >= DWELL_S:
                    dwell_sent = True
                    emit(i, "DWELL", eid, tr.zone, minutes=round((i - still_since) / FPS / 60, 2),
                         seconds=round((i - still_since) / FPS))
            else:
                still_zone = None
        last_r = d["readings"][-1][1]
        if last < n - 1 - 2 and moving(last_r):
            emit(last, "EXIT", eid, last_r.zone, note="left view")
            log(last, f"{who} left view along {where(last_r.zone)}", eid)

    # The loading job: forklift starts work at the kerb, a person comes near it, the load is set down.
    by_label = lambda word: [e for e in mem.entities.values() if word in e.label.lower()]  # noqa: E731
    forklift, truck, cargo = by_label("forklift"), by_label("truck"), [e for e in mem.entities.values() if e.kind == "object"]
    if forklift:
        fk = forklift[0]
        working = [(i, tr) for i, tr in info[fk.entity_id]["readings"] if tr.action in ("loading", "carrying")]
        if working:
            i, tr = next(((i, tr) for i, tr in working if tr.zone == "loading_bay"), working[0])
            target = f" {mem.display_name(truck[0]).lower()}" if truck else ""
            emit(i, "FORKLIFT_AT_KERB", fk.entity_id, tr.zone, truck=truck[0].entity_id if truck else None)
            log(i, f"{mem.display_name(fk)} loading the{target} at {where(tr.zone)}", fk.entity_id)
            done = next((j for j, tr2 in info[fk.entity_id]["readings"] if j > working[-1][0] - 20 and j > i
                         and tr2.action == "moving"), None)
            if done is not None and cargo:
                emit(done, "LOAD_COMPLETE", cargo[0].entity_id, "loading_bay", onto=truck[0].entity_id if truck else None)
                log(done, f"{mem.display_name(cargo[0])} set down on the{target}; forklift backing away",
                    cargo[0].entity_id)
        # A person within reach of the forklift while it is working.
        fk_tracks = {t.track_id for t in tracks if entity_of.get(t.track_id) == fk.entity_id}
        for i in sorted(readings):
            fk_r = [tr for tr in readings[i].tracks if tr.track_id in fk_tracks and tr.action in ("loading", "carrying", "moving")]
            people = [tr for tr in readings[i].tracks if tr.real and tr.kind == "person" and tr.track_id in entity_of
                      and tr.track_id not in driver_of]
            if not fk_r or not people:
                continue
            fb = next(t.boxes[i] for t in tracks if t.track_id == fk_r[0].track_id)
            for p in people:
                pb = next(t.boxes[i] for t in tracks if t.track_id == p.track_id)
                gap = np.hypot((fb[0] + fb[2] - pb[0] - pb[2]) / 2, (fb[1] + fb[3] - pb[1] - pb[3]) / 2)
                if gap < 0.3 * 640:
                    emit(i, "PERSON_NEAR_MACHINE", entity_of[p.track_id], p.zone, machine=fk.entity_id, gap_px=round(gap))
                    log(i, f"{mem.display_name(mem.entities[entity_of[p.track_id]])} working close to the forklift",
                        entity_of[p.track_id])
                    break
            else:
                continue
            break

    # Traffic passing in the lane while the forklift works at the kerb.
    work = [e.sec for e in events if e.type in ("FORKLIFT_AT_KERB", "LOAD_COMPLETE")]
    if work:
        lo, hi = min(work), max(work) + 3
        for eid, d in info.items():
            moving_frames = [i for i, tr in d["readings"] if tr.action == "driving past" and tr.zone == "street"
                             and lo <= START_SEC + i // FPS <= hi]
            if moving_frames and forklift:
                emit(moving_frames[0], "TRAFFIC_DURING_LOADING", forklift[0].entity_id, "street", passing=eid)
                log(moving_frames[0], f"{mem.display_name(mem.entities[eid])} driving past the forklift work", eid)
                break

    engine = RuleEngine(load_rules(RULES), mem)
    alerts = []
    for ev in sorted(events, key=lambda e: e.sec):
        alerts += [a for a, _ in engine.evaluate(ev)]

    # ---- frames, observations, overlays -------------------------------------------------------------
    frames, observations, last_text = [], [], ""
    for i, p in enumerate(paths):
        sec = START_SEC + i // FPS
        r = readings.get(i)
        if r and r.changes != "No change.":
            last_text = r.changes
        objs = [ObjectObs(label=tr.label or "object", kind=tr.kind if tr.kind in ("person", "vehicle") else "vehicle",
                          color=tr.color, clothing=tr.clothing, action=ACTIONS.get(tr.action, "unknown"))
                for tr in (r.tracks if r else []) if tr.real]
        desc = last_text or "(not described yet)"
        obs = Observation(frame_id=ids[i], ts=iso("2026-12-08", sec), sec=sec, mission_id="VID2", zone="loading_bay",
                          source="vlm", objects=objs, lighting="day", visibility="good", raw_description=desc,
                          perceived_by="vlm" if r else "carried")
        observations.append(obs.model_dump() | {"entity_ids": [entity_of.get(t.track_id) for t in tracks
                                                                 if i in t.boxes and t.track_id in entity_of]})
        frames.append({"frame_id": ids[i], "ts": obs.ts, "sec": sec, "t": round(i / FPS, 2), "mission_id": "VID2",
                       "parent_mission": "VID2", "zone": "loading_bay", "description": desc,
                       "telemetry": {"mission_id": "VID2", "phase": "HOVER", "x_m": None, "y_m": None, "alt_m": 25.0,
                                     "heading_deg": 30.0, "gimbal_pitch_deg": -40.0, "battery_pct": round(88 - i * 0.01, 1),
                                     "wind_mps": 2.4, "gps_ok": True},
                       "lighting": "day", "visibility": "good", "image": f"/media/{name}/{p.name}",
                       "detector": counts[i], "cascade": new[i], "old_cascade": old[i], "described": bool(r)})
    overlay = {"fps": FPS, "width": 640, "height": int(np.asarray(grays[0]).shape[0]),
               "frames": [[{"id": entity_of.get(t.track_id), "track": t.track_id, "box": [round(v) for v in t.boxes[i]]}
                           for t in tracks if i in t.boxes and t.track_id in entity_of] for i in range(n)]}

    key = [marked[i] for i in send][:: max(1, len(send) // 6)][:6]
    try:
        sentence, summary_model = summarise(key, [r.changes for r in readings.values() if r.changes != "No change."])
    except (LLMUnavailable, ValueError):
        sentence, summary_model = "", "unavailable"

    # ---- experiment numbers --------------------------------------------------------------------------
    def distinct(texts):
        return round(len(set(texts)) / len(texts), 3) if texts else None

    def presence_agreement(get_objs):
        agree = {"person": [], "vehicle": []}
        for i in send:
            got = get_objs(i)
            if got is None:
                continue
            for kind in agree:
                agree[kind].append((kind in got) == any(d["kind"] == kind for d in detections[i]))
        return {k: round(sum(v) / len(v), 3) if v else None for k, v in agree.items()}

    v3_texts = [readings[i].changes for i in send if i in readings]
    experiment = {
        "frames_described": len(readings),
        "v2": {"distinct_ratio": distinct([v2[i].caption for i in send if i in v2]),
               "agreement_with_detr": presence_agreement(lambda i: {o.kind for o in v2[i].objects} if i in v2 else None)},
        "v3": {"distinct_ratio": distinct(v3_texts), "no_change_frames": sum(t == "No change." for t in v3_texts),
               "agreement_with_detr": presence_agreement(
                   lambda i: {tr.kind for tr in readings[i].tracks if tr.real} if i in readings else None),
               "note": "v3 sees DETR's numbered boxes, so its agreement with DETR is partly by construction"},
        "tracks": len(tracks), "tracks_rejected_by_vlm": rejected,
        "moving_tracks": {k: round(v, 1) for k, v in speed.items() if v >= MOVING_PX}, "drivers": driver_of, "tracks_merged_by_vlm": alias,
        "cascade": {"frames": n, "old_sent": sum(d["send"] for d in old), "track_sent": len(send),
                    "old_saved_pct": round(100 * (1 - sum(d["send"] for d in old) / n), 1),
                    "track_saved_pct": round(100 * (1 - len(send) / n), 1)},
    }

    out = ROOT / "data" / "processed" / name
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "frames": frames, "observations": observations, "entities": mem.snapshot(),
        "events": [e.model_dump() for e in events], "alerts": [a.model_dump() for a in alerts],
        "logs": [l.model_dump() for l in sorted(logs, key=lambda l: (l.sec, l.frame_id))], "actions": [],
        "decisions": engine.decisions, "reasoner_trace": [], "overlay": overlay,
        "vlm": {ids[i]: readings[i].model_dump() for i in sorted(readings)},
        "summaries": {"windows": [], "missions": [], "day": {"digest": "", "one_sentence": sentence, "model": summary_model}},
        "meta": {"scenario": name, "date": "2026-12-08", "frames_in": n, "frames_processed": n, "fps": FPS,
                 "vlm_frames": len(readings), "cascade_sent": len(send), "vlm_models": sorted(models),
                 "calls_saved_pct": experiment["cascade"]["track_saved_pct"], "source": source_note, "site": site,
                 "video": f"/media/{name}/clip.mp4", "object_counts": dict(Counter(e.label for e in mem.entities.values())),
                 "use_llm": True, "use_reasoner": False, "experiment": experiment},
    }
    for k, v in result.items():
        (out / f"{k}.json").write_text(json.dumps(v, indent=1))
    print("summary:", sentence)
    print("entities:", [(e.entity_id, mem.display_name(e)) for e in mem.entities.values()])
    print("alerts:", [a.message for a in alerts])
    print("experiment:", json.dumps(experiment, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--name", default="video_bay")
    ap.add_argument("--site", default="the loading bay of a small warehouse, with a street and parked cars beside it")
    ap.add_argument("--source", default="")
    ap.add_argument("--no-v2", action="store_true")
    args = ap.parse_args()
    run(Path(args.video), args.name, args.site, args.source, compare_v2=not args.no_v2)
