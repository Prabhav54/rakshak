"""Real video track: sample frames, decide which ones are worth a VLM call, describe them, and run the
same memory/events/rules pipeline as the scripted days.

    python -m backend.video.process data/videos/raw/oak_park_480p.webm --name video_oakpark

The cascade, cheapest first:
  1. pixel change vs the last frame we described (numpy, microseconds)
  2. DETR object detector, run locally (counts people and vehicles; a change in counts matters)
  3. CLIP image embedding distance (did the scene change in meaning, not just pixels?)
A frame goes to Gemini only if one of these says "something changed", or 8 s passed since the last
described frame. Every other frame reuses the last description. We record how many calls this saved.
"""
import argparse
import io
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image
from pydantic import BaseModel

from backend.core.clock import iso
from backend.core.events import EventBuilder
from backend.core.memory import Memory
from backend.core.rules import RuleEngine, load_rules
from backend.core.schemas import Observation, ObjectObs
from backend.llm.gemini import LLMUnavailable, get_llm

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
MEDIA = ROOT / "data" / "processed" / "media"
START_SEC = 16 * 3600 + 30 * 60  # treat the clip as recorded at 16:30
MAX_GAP_S = 8
VLM_BATCH = 6
COCO_KEEP = {"person": "person", "car": "vehicle", "truck": "vehicle", "bus": "vehicle", "motorcycle": "vehicle",
             "bicycle": "vehicle", "dog": "animal", "cat": "animal"}


class VideoFrameReading(BaseModel):
    frame_id: str
    caption: str
    zone: str
    objects: list[ObjectObs]
    visibility: str = "good"


class VideoBatch(BaseModel):
    frames: list[VideoFrameReading]


class CaptionBatch(BaseModel):
    captions: list[str]


def extract(video: Path, out_dir: Path, fps: int = 1) -> list[Path]:
    import imageio_ffmpeg
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-vf", f"fps={fps},scale=640:-2",
                    "-q:v", "4", str(out_dir / "f%04d.jpg")], check=True)
    return sorted(out_dir.glob("f*.jpg"))


def small_gray(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L").resize((64, 36)), dtype=np.float32) / 255


class Detector:
    def __init__(self):
        from transformers import DetrForObjectDetection, DetrImageProcessor
        self.proc = DetrImageProcessor.from_pretrained("facebook/detr-resnet-50", revision="no_timm")
        self.model = DetrForObjectDetection.from_pretrained("facebook/detr-resnet-50", revision="no_timm").eval()

    def counts(self, path: Path) -> dict:
        import torch
        img = Image.open(path).convert("RGB")
        with torch.no_grad():
            out = self.model(**self.proc(images=img, return_tensors="pt"))
        res = self.proc.post_process_object_detection(out, threshold=0.7, target_sizes=[img.size[::-1]])[0]
        c: dict[str, int] = {}
        for label in res["labels"].tolist():
            name = self.model.config.id2label[label]
            if name in COCO_KEEP:
                c[name] = c.get(name, 0) + 1
        return c


class Clip:
    def __init__(self):
        from transformers import CLIPModel, CLIPProcessor
        self.model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").eval()
        self.proc = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")

    def image_vecs(self, paths: list[Path]) -> np.ndarray:
        import torch
        vecs = []
        for i in range(0, len(paths), 16):
            imgs = [Image.open(p).convert("RGB") for p in paths[i:i + 16]]
            with torch.no_grad():
                v = self.model.get_image_features(**self.proc(images=imgs, return_tensors="pt"))
            v = v.pooler_output if hasattr(v, "pooler_output") else v
            vecs.append(torch.nn.functional.normalize(v, dim=-1).numpy())
        return np.concatenate(vecs).astype(np.float32)


def cascade(paths: list[Path], counts: list[dict], clip_vecs: np.ndarray) -> list[dict]:
    decisions, last = [], None
    for i, p in enumerate(paths):
        gray = small_gray(p)
        if last is None:
            decisions.append({"send": True, "why": "first frame", "pixel": None, "clip": None})
            last = i
            continue
        pixel = float(np.abs(gray - small_gray(paths[last])).mean())
        clip_dist = float(1 - clip_vecs[i] @ clip_vecs[last])
        counts_changed = counts[i] != counts[last]
        why = None
        if i - last >= MAX_GAP_S:
            why = f"{MAX_GAP_S}s since last description"
        elif counts_changed and pixel > 0.03:
            why = f"detector counts changed {counts[last]} -> {counts[i]}"
        elif clip_dist > 0.12:
            why = f"scene changed (CLIP distance {clip_dist:.2f})"
        decisions.append({"send": why is not None, "why": why or "no meaningful change", "pixel": round(pixel, 3),
                          "clip": round(clip_dist, 3)})
        if why:
            last = i
    return decisions


def jpeg_bytes(path: Path) -> bytes:
    buf = io.BytesIO()
    Image.open(path).convert("RGB").save(buf, "JPEG", quality=80)
    return buf.getvalue()


def describe(paths: list[Path], ids: list[str], version: str = "v2", chain="fast"):
    template = (PROMPTS / f"vlm_frame_{version}.md").read_text().replace("{ids}", ", ".join(ids))
    images = [jpeg_bytes(p) for p in paths]
    schema = VideoBatch if version == "v2" else CaptionBatch
    return get_llm().complete_json(f"vlm_{version}", template, schema, chain=chain, images=images)


def summarise(paths: list[Path], captions: list[str]) -> tuple[str, str]:
    class Summary(BaseModel):
        one_sentence: str

    prompt = ("These are keyframes, in order, from one drone clip, plus captions for the whole clip. "
              "Write one sentence (under 30 words) summarising what the video shows, as a security analyst would.\n"
              "Captions:\n" + "\n".join(dict.fromkeys(captions)))
    s, model, _ = get_llm().complete_json("video_summary", prompt, Summary, chain="strong",
                                          images=[jpeg_bytes(p) for p in paths])
    return s.one_sentence, model


def run(video: Path, name: str, source_note: str):
    folder = MEDIA / name
    paths = extract(video, folder)
    ids = [f"{name}-{i + 1:04d}" for i in range(len(paths))]
    print(f"{len(paths)} frames extracted")

    det = Detector()
    counts = [det.counts(p) for p in paths]
    clip = Clip()
    clip_vecs = clip.image_vecs(paths)
    decisions = cascade(paths, counts, clip_vecs)
    send = [i for i, d in enumerate(decisions) if d["send"]]
    print(f"cascade: {len(send)} of {len(paths)} frames need the VLM")

    readings: dict[int, VideoFrameReading] = {}
    models = set()
    for b in range(0, len(send), VLM_BATCH):
        chunk = send[b:b + VLM_BATCH]
        try:
            batch, model, _ = describe([paths[i] for i in chunk], [ids[i] for i in chunk])
            models.add(model)
            by_id = {r.frame_id: r for r in batch.frames}
            for i in chunk:
                if ids[i] in by_id:
                    readings[i] = by_id[ids[i]]
        except (LLMUnavailable, ValueError) as e:
            print("  VLM batch failed:", str(e)[:120])

    # Build observations: frames not sent reuse the latest description.
    mem = Memory()
    builder = EventBuilder(mem)
    engine = RuleEngine(load_rules(), mem)
    frames, observations, alerts, last_reading = [], [], [], None
    for i, p in enumerate(paths):
        sec = START_SEC + i
        if i in readings:
            last_reading = readings[i]
        r = last_reading
        tel = {"mission_id": "VID1", "phase": "PATROL", "x_m": None, "y_m": None, "alt_m": 40.0,
               "heading_deg": 90.0, "gimbal_pitch_deg": -45.0, "battery_pct": round(92 - i * 0.03, 1),
               "wind_mps": 3.2, "gps_ok": True}
        desc = r.caption if r else "(not described)"
        zone = (r.zone if r else "other").lower()
        obs = Observation(frame_id=ids[i], ts=iso("2026-12-08", sec), sec=sec, mission_id="VID1", zone=zone,
                          source="vlm", objects=r.objects if (r and i in readings) else [], lighting="day",
                          visibility="poor" if r and r.visibility == "poor" else "good", raw_description=desc,
                          perceived_by="vlm" if i in readings else "carried")
        observations.append(obs)
        frames.append({"frame_id": ids[i], "ts": obs.ts, "sec": sec, "mission_id": "VID1", "parent_mission": "VID1",
                       "zone": zone, "description": desc, "telemetry": tel, "lighting": "day",
                       "visibility": obs.visibility, "image": f"/media/{name}/{p.name}", "detector": counts[i],
                       "cascade": decisions[i]})
        for ev in builder.process(obs, tel):
            alerts += [a for a, _ in engine.evaluate(ev)]

    key = [paths[i] for i in send][:: max(1, len(send) // 8)][:8]
    try:
        sentence, summary_model = summarise(key, [readings[i].caption for i in sorted(readings)])
    except (LLMUnavailable, ValueError):
        sentence, summary_model = "", "unavailable"
    total_objects = {}
    for o in observations:
        for ob in o.objects:
            total_objects[ob.label] = total_objects.get(ob.label, 0) + 1

    out = ROOT / "data" / "processed" / name
    out.mkdir(parents=True, exist_ok=True)
    obs_rows = [o.model_dump() | {"entity_ids": builder.frame_entities.get(o.frame_id, [])} for o in observations]
    result = {
        "frames": frames, "observations": obs_rows, "entities": mem.snapshot(),
        "events": [e.model_dump() for e in builder.events], "alerts": [a.model_dump() for a in alerts],
        "logs": [l.model_dump() for l in builder.logs], "actions": [], "decisions": engine.decisions,
        "reasoner_trace": [],
        "summaries": {"windows": [], "missions": [], "day": {"digest": "", "one_sentence": sentence, "model": summary_model}},
        "meta": {"scenario": name, "date": "2026-12-08", "frames_in": len(paths), "frames_processed": len(paths),
                 "vlm_frames": len(readings), "cascade_sent": len(send), "vlm_models": sorted(models),
                 "calls_saved_pct": round(100 * (1 - len(send) / len(paths)), 1), "source": source_note,
                 "object_counts": total_objects, "use_llm": True, "use_reasoner": False},
    }
    for k, v in result.items():
        (out / f"{k}.json").write_text(json.dumps(v, indent=1))
    clip_rows = [{"frame_id": ids[i], "scenario": name, "vec": clip_vecs[i].round(5).tolist()} for i in range(len(paths))]
    (ROOT / "data" / "processed" / "clip_vectors.json").write_text(json.dumps(clip_rows))
    print("summary:", sentence)
    print("meta:", result["meta"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--name", default="video_oakpark")
    ap.add_argument("--source", default="")
    args = ap.parse_args()
    run(Path(args.video), args.name, args.source)
