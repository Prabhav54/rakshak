"""The real-video tracker and the warehouse clip's committed outputs."""
import json
import re
from pathlib import Path

import numpy as np

from backend.video.scene import track_cascade
from backend.video.track import camera_shift, iou, link

BAY = Path(__file__).resolve().parents[1] / "data" / "processed" / "video_bay"


def box(x, y, w=40, h=20):
    return [x, y, x + w, y + h]


def test_iou_basics():
    assert iou(box(0, 0), box(0, 0)) == 1
    assert iou(box(0, 0), box(100, 100)) == 0


def test_camera_shift_finds_a_pan():
    rng = np.random.default_rng(0)
    img = rng.random((90, 160)).astype(np.float32)
    moved = np.roll(img, (3, -7), axis=(0, 1))  # picture moved 7 px left, 3 px down
    dx, dy = camera_shift(img, moved)
    assert (round(dx), round(dy)) == (-7, 3)


def test_link_follows_a_box_when_the_camera_pans():
    # The car is still; the camera pans 30 px per frame, so the box slides. Without the shift, IoU is 0
    # between frames and the tracker would start a new track every frame.
    dets = [[{"kind": "vehicle", "label": "car", "box": box(100 - 30 * i, 50)}] for i in range(6)]
    shifts = [(0.0, 0.0)] + [(-30.0, 0.0)] * 5
    assert len(link(dets, shifts)) == 1
    assert len(link(dets)) == 0  # each fragment is shorter than MIN_FRAMES, so all dropped


def test_link_never_joins_a_person_to_a_car():
    dets = [[{"kind": "vehicle", "label": "car", "box": box(10, 10)},
             {"kind": "person", "label": "person", "box": box(12, 10)}] for _ in range(5)]
    tracks = link(dets)
    assert sorted(t.kind for t in tracks) == ["person", "vehicle"]


def test_track_cascade_sends_on_appear_and_on_the_gap():
    class T:
        def __init__(self, first, last):
            self.first, self.last = first, last
    d = track_cascade(40, [T(0, 39), T(10, 39)], max_gap=16)
    sent = [i for i, x in enumerate(d) if x["send"]]
    assert sent == [0, 10, 26]


def test_bay_logs_follow_the_brief_format():
    logs = json.loads((BAY / "logs.json").read_text())
    assert logs and all(re.search(r", \d\d:\d\d:\d\d\.$", l["text"]) for l in logs)
    assert not any("roof" in l["text"] for l in logs)  # zone hysteresis removed one-off misreads


def test_bay_alerts_are_the_two_safety_findings():
    # Truth (data/videos/video_bay.truth.json): forklift at the kerb, and a car passing while it loads.
    # The forklift's own driver must not count as a person near the machine.
    alerts = json.loads((BAY / "alerts.json").read_text())
    kinds = sorted(a["kind"] for a in alerts)
    assert kinds == ["forklift_at_kerb", "traffic_during_loading"]
    frames = {f["frame_id"] for f in json.loads((BAY / "frames.json").read_text())}
    assert all(set(a["evidence_frame_ids"]) <= frames for a in alerts)


def test_bay_has_one_truck_one_forklift():
    names = [e["name"].lower() for e in json.loads((BAY / "entities.json").read_text())]
    assert sum("flatbed" in n for n in names) == 1
    assert sum("forklift" in n and "driver" not in n for n in names) == 1
    assert sum("driver" in n for n in names) == 1


def test_inside_share_marks_a_driver():
    from backend.video.track import Track, inside_share
    lift = Track("T1", "vehicle", "truck", {i: [100, 100, 200, 200] for i in range(5)})
    driver = Track("T2", "person", "person", {i: [130, 120, 160, 150] for i in range(5)})
    walker = Track("T3", "person", "person", {i: [210, 120, 240, 150] for i in range(5)})
    assert inside_share(driver, [lift])[0] == 1.0
    assert inside_share(walker, [lift])[0] == 0.0


def test_ground_speed_ignores_camera_pan():
    from backend.video.track import Track, ground_speed
    still = Track("T1", "vehicle", "car", {i: [100 - 30 * i, 50, 140 - 30 * i, 70] for i in range(5)})
    shifts = [(0.0, 0.0)] + [(-30.0, 0.0)] * 4
    assert ground_speed(still, shifts) == 0.0
    driving = Track("T2", "vehicle", "car", {i: [100 - 20 * i, 50, 140 - 20 * i, 70] for i in range(5)})
    assert ground_speed(driving, [(0.0, 0.0)] * 5) == 20.0
