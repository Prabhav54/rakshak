"""Experiment: vision prompt v1 (free-text caption) vs v2 (structured checklist) on the same real frames.

There is no hand-labelled truth for the video, so DETR (run on every frame anyway) is the reference.
It is not perfect either, so this measures agreement, not accuracy.
"""
import json
from pathlib import Path

from backend.core.perception import regex_parse
from backend.video.process import MEDIA, describe

ROOT = Path(__file__).resolve().parents[1]
NAME = "video_oakpark"
VEHICLES = {"car", "truck", "bus", "van", "pickup truck", "suv"}


def pick_frames(frames: list[dict], n: int = 18) -> list[dict]:
    with_person = [f for f in frames if "person" in f["detector"]]
    with_vehicle = [f for f in frames if f["detector"] and f not in with_person]
    empty = [f for f in frames if not f["detector"]]
    chosen = with_person[:6] + with_vehicle[:6] + empty[::max(1, len(empty) // 6)][:6]
    return sorted(chosen[:n], key=lambda f: f["frame_id"])


def score(frames: list[dict], objects_per_frame: list[list]) -> dict:
    person_ok = vehicle_ok = colour_filled = vehicles_total = 0
    count_err = 0
    for f, objs in zip(frames, objects_per_frame):
        det = f["detector"]
        det_vehicles = sum(v for k, v in det.items() if k in VEHICLES)
        vlm_vehicles = [o for o in objs if o.kind == "vehicle" or o.label in VEHICLES]
        person_ok += ("person" in det) == any(o.kind == "person" for o in objs)
        vehicle_ok += (det_vehicles > 0) == (len(vlm_vehicles) > 0)
        count_err += abs(det_vehicles - len(vlm_vehicles))
        vehicles_total += len(vlm_vehicles)
        colour_filled += sum(1 for o in vlm_vehicles if o.color)
    n = len(frames)
    return {"frames": n, "person_presence_agrees": round(person_ok / n, 3),
            "vehicle_presence_agrees": round(vehicle_ok / n, 3),
            "vehicle_count_mean_abs_error": round(count_err / n, 2),
            "vehicles_with_colour": round(colour_filled / vehicles_total, 3) if vehicles_total else None}


def main():
    frames = pick_frames(json.loads((ROOT / "data" / "processed" / NAME / "frames.json").read_text()))
    paths = [MEDIA / NAME / Path(f["image"]).name for f in frames]
    ids = [f["frame_id"] for f in frames]
    result = {"frame_ids": ids, "reference": "DETR detections on the same frames"}
    for version in ("v1", "v2"):
        objects, models, examples = [], set(), []
        for i in range(0, len(frames), 6):
            batch, model, _ = describe(paths[i:i + 6], ids[i:i + 6], version=version)
            models.add(model)
            if version == "v1":
                # Free text has to be parsed into objects before the pipeline can use it.
                for cap in batch.captions[:len(ids[i:i + 6])]:
                    objects.append(regex_parse("x", cap).objects)
                    examples.append(cap)
            else:
                by_id = {r.frame_id: r for r in batch.frames}
                for fid in ids[i:i + 6]:
                    r = by_id.get(fid)
                    objects.append(r.objects if r else [])
                    examples.append(r.caption if r else "")
        result[version] = score(frames, objects) | {"model": ", ".join(sorted(models)), "examples": examples[:4]}
        print(version, {k: v for k, v in result[version].items() if k != "examples"})
    out = ROOT / "data" / "processed" / "experiments" / "vlm_prompts.json"
    out.write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
