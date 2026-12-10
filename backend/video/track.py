"""Tracking for the real-video path: DETR boxes per frame, linked into tracks by overlap.

A track is one physical thing across frames (T1 = the flatbed truck, T4 = a car driving past). This is
what gives real pixels an identity, the same job entity memory does for scripted text. The VLM later
names and describes each track by its number (the numbered boxes are drawn on the frames it sees).

The camera is on a moving drone, so everything in the picture slides between frames. Plain IoU
matching broke the clip into 57 fragments. Two fixes: estimate the camera's shift between frames
(phase correlation, a few lines of FFT) and move the old boxes by it before matching; and accept a
match by centre distance when the boxes changed size (the drone also descends). Tracks shorter than
MIN_FRAMES are noise and dropped. A track survives up to MAX_MISSES frames without a match.
"""
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

KEEP = {"person": "person", "car": "vehicle", "truck": "vehicle", "bus": "vehicle", "motorcycle": "vehicle",
        "bicycle": "vehicle"}
MIN_IOU = 0.25
MAX_MISSES = 3
MIN_SCORE = 0.7
MIN_FRAMES = 4  # 1 s at 4 fps


def iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


@dataclass
class Track:
    track_id: str
    kind: str                     # person | vehicle
    label: str                    # DETR's label of the first box
    boxes: dict[int, list[float]] = field(default_factory=dict)  # frame index -> [x1, y1, x2, y2] in pixels
    misses: int = 0
    pred: list[float] | None = None  # where the last box should be now, after camera movement

    @property
    def first(self) -> int:
        return min(self.boxes)

    @property
    def last(self) -> int:
        return max(self.boxes)

    def last_box(self):
        return self.pred or self.boxes[self.last]


class Detector:
    def __init__(self):
        from transformers import DetrForObjectDetection, DetrImageProcessor
        self.proc = DetrImageProcessor.from_pretrained("facebook/detr-resnet-50", revision="no_timm")
        self.model = DetrForObjectDetection.from_pretrained("facebook/detr-resnet-50", revision="no_timm").eval()

    def boxes(self, path: Path) -> list[dict]:
        import torch
        img = Image.open(path).convert("RGB")
        with torch.no_grad():
            out = self.model(**self.proc(images=img, return_tensors="pt"))
        res = self.proc.post_process_object_detection(out, threshold=MIN_SCORE, target_sizes=[img.size[::-1]])[0]
        found = []
        for score, label, box in zip(res["scores"].tolist(), res["labels"].tolist(), res["boxes"].tolist()):
            name = self.model.config.id2label[label]
            if name in KEEP:
                found.append({"label": name, "kind": KEEP[name], "score": round(score, 3),
                              "box": [round(v, 1) for v in box]})
        return found


def camera_shift(prev: np.ndarray, cur: np.ndarray) -> tuple[float, float]:
    """How far the picture moved between two grey frames, in pixels (phase correlation)."""
    f = np.fft.fft2(prev) * np.conj(np.fft.fft2(cur))
    r = np.fft.ifft2(f / (np.abs(f) + 1e-9)).real
    dy, dx = np.unravel_index(np.argmax(r), r.shape)
    h, w = prev.shape
    dy, dx = (dy - h if dy > h // 2 else dy), (dx - w if dx > w // 2 else dx)
    return -float(dx), -float(dy)


def gray(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L"), dtype=np.float32)


def similarity(a, b) -> float:
    """IoU, or a smaller score for boxes whose centres are close and whose sizes are within 2x."""
    o = iou(a, b)
    if o >= MIN_IOU:
        return o
    wa, ha, wb, hb = a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1]
    dist = np.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2)
    if dist < 0.5 * max(wa, ha, wb, hb) and 0.5 < (wa * ha) / max(1, wb * hb) < 2:
        return MIN_IOU
    return 0.0


def link(detections: list[list[dict]], shifts: list[tuple[float, float]] | None = None) -> list[Track]:
    """Greedy matching, frame by frame. Same kind only: a person box never continues a car track.
    shifts[i] is the camera's movement from frame i-1 to frame i."""
    tracks: list[Track] = []
    live: list[Track] = []
    for i, dets in enumerate(detections):
        dx, dy = shifts[i] if shifts else (0.0, 0.0)
        for t in live:  # where the old box would be now, given how the camera moved
            x1, y1, x2, y2 = t.last_box()
            t.pred = [x1 + dx, y1 + dy, x2 + dx, y2 + dy]
        pairs = sorted(((similarity(t.last_box(), d["box"]), ti, di) for ti, t in enumerate(live)
                        for di, d in enumerate(dets) if t.kind == d["kind"]), reverse=True)
        used_t, used_d = set(), set()
        for score, ti, di in pairs:
            if score < MIN_IOU or ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            live[ti].boxes[i] = dets[di]["box"]
            live[ti].pred = None
            live[ti].misses = 0
        for ti, t in enumerate(live):
            if ti not in used_t:
                t.misses += 1
        for di, d in enumerate(dets):
            if di not in used_d:
                t = Track(f"T{len(tracks) + 1}", d["kind"], d["label"], {i: d["box"]})
                tracks.append(t)
                live.append(t)
        live = [t for t in live if t.misses <= MAX_MISSES]
    kept = stitch([t for t in tracks if len(t.boxes) >= MIN_FRAMES], shifts)
    for n, t in enumerate(kept, 1):
        t.track_id = f"T{n}"
    return kept


def stitch(tracks: list[Track], shifts, max_gap: int = 4) -> list[Track]:
    """Join a track that ended to one that starts within max_gap frames close to where it would be.
    The drone descends during the clip, so parked cars grow and drift and the tracker loses them."""
    tracks = sorted(tracks, key=lambda t: t.first)
    merged: list[Track] = []
    for t in tracks:
        best = None
        for m in merged:
            gap = t.first - m.last
            if m.kind != t.kind or not 0 < gap <= max_gap:
                continue
            x1, y1, x2, y2 = m.boxes[m.last]
            for j in range(m.last + 1, t.first + 1):
                dx, dy = shifts[j] if shifts else (0.0, 0.0)
                x1, y1, x2, y2 = x1 + dx, y1 + dy, x2 + dx, y2 + dy
            score = similarity([x1, y1, x2, y2], t.boxes[t.first])
            if score >= MIN_IOU and (best is None or score > best[0]):
                best = (score, m)
        if best:
            best[1].boxes.update(t.boxes)
        else:
            merged.append(t)
    return merged


def draw_marks(path: Path, tracks: list[Track], index: int, out: Path) -> Path:
    """The frame with each visible track's box and number, for the VLM to refer to."""
    img = Image.open(path).convert("RGB")
    d = ImageDraw.Draw(img)
    for t in tracks:
        if index in t.boxes:
            x1, y1, x2, y2 = t.boxes[index]
            d.rectangle([x1, y1, x2, y2], outline=(255, 80, 0), width=3)
            d.rectangle([x1, max(0, y1 - 18), x1 + 9 * len(t.track_id) + 8, max(18, y1)], fill=(255, 80, 0))
            d.text((x1 + 4, max(0, y1 - 16)), t.track_id, fill=(0, 0, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=85)
    return out


MOVING_PX = 6.0  # px per frame at 640 px wide and 4 fps; parked things measured <= 4.3, passing cars 9.7 and 11


def ground_speed(t: Track, shifts) -> float:
    """Median movement of the box centre per frame after removing the camera's own movement. The VLM
    called a car driving past "parked"; this number does not depend on its opinion."""
    fr = sorted(t.boxes)
    steps = []
    for a, b in zip(fr, fr[1:]):
        (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2) = t.boxes[a], t.boxes[b]
        cam_x = sum(shifts[j][0] for j in range(a + 1, b + 1))
        cam_y = sum(shifts[j][1] for j in range(a + 1, b + 1))
        dx, dy = (bx1 + bx2 - ax1 - ax2) / 2 - cam_x, (by1 + by2 - ay1 - ay2) / 2 - cam_y
        steps.append(np.hypot(dx, dy) / (b - a))
    return float(np.median(steps)) if steps else 0.0


def inside_share(person: Track, vehicles: list[Track], min_cover: float = 0.8) -> tuple[float, Track | None]:
    """Share of the person's frames in which their box lies (80%+) inside a vehicle's box: a driver."""
    best, hits = None, Counter()
    for i, (x1, y1, x2, y2) in person.boxes.items():
        area = max(1.0, (x2 - x1) * (y2 - y1))
        for v in vehicles:
            if i in v.boxes:
                vx1, vy1, vx2, vy2 = v.boxes[i]
                inter = max(0, min(x2, vx2) - max(x1, vx1)) * max(0, min(y2, vy2) - max(y1, vy1))
                if inter / area >= min_cover:
                    hits[v.track_id] += 1
                    break
    if not hits:
        return 0.0, None
    vid, n = hits.most_common(1)[0]
    return n / len(person.boxes), next(v for v in vehicles if v.track_id == vid)

