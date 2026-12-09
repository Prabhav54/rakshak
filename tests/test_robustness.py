"""Robustness: messy inputs the real world will produce."""
import json
import random
import time

from backend.core.perception import regex_parse
from backend.core.pipeline import SCEN, DayRun


def frames(name="day1"):
    return [json.loads(l) for l in open(SCEN / f"{name}.jsonl")]


def summary(result):
    return sorted((a["kind"], a["ts"][11:16]) for a in result["alerts"])


def test_out_of_order_frames_give_same_alerts():
    ordered = DayRun("day1", use_llm=False, verbose=False, write=False).run()
    shuffled_frames = frames()
    random.Random(3).shuffle(shuffled_frames)
    shuffled = DayRun("day1", use_llm=False, verbose=False, write=False, frames_override=shuffled_frames).run()
    assert summary(ordered) == summary(shuffled)


def test_missing_gps_does_not_crash():
    fs = frames()[:300]
    for f in fs[::7]:
        f["telemetry"].update(x_m=None, y_m=None, gps_ok=False)
    res = DayRun("day1", use_llm=False, verbose=False, write=False, frames_override=fs).run()
    assert any(f["zone"] == "unknown" for f in res["frames"])


def test_typos_and_paraphrases_in_fallback_parser():
    cases = {
        "blue Ford F-150 pikup parked by the garage": ("vehicle", "blue"),
        "Blue truck parked at the garge": ("vehicle", "blue"),
        "someone in a grey jacket walking off with the parcel": ("person", None),
        "GREY SMOKE rising from the garage roof vent": ("hazard", None),
    }
    for text, (kind, color) in cases.items():
        o = regex_parse("x", text).objects[0]
        assert o.kind == kind, text
        if color:
            assert o.color == color, text


def test_burst_of_500_frames_is_fast():
    fs = frames()[:500]
    t0 = time.time()
    DayRun("day1", use_llm=False, verbose=False, write=False, frames_override=fs).run()
    per_frame_ms = (time.time() - t0) * 1000 / 500
    assert per_frame_ms < 5, f"{per_frame_ms:.2f} ms per frame"
