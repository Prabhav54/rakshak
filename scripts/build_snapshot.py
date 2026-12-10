"""Copy the precomputed data into frontend/public/snapshot.

The site reads these files whenever the API is slow or asleep, so the deployed link always works.
Run after the pipeline, the eval and the cache builders.
"""
import json
import shutil
from pathlib import Path

import yaml

from backend.app import views

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "frontend" / "public" / "snapshot"


def write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")))


def scale_numbers() -> dict:
    """Measured per-day numbers for the How-it-works scale panel; the page only multiplies them out."""
    import math
    out = {}
    report = json.loads((PROCESSED / "eval_report.json").read_text()) if (PROCESSED / "eval_report.json").exists() else {}
    for day in ("day1", "day2", "day3"):
        if not (PROCESSED / day / "meta.json").exists():
            continue
        frames = [json.loads(l) for l in open(ROOT / "data" / "scenarios" / f"{day}.jsonl")]
        distinct = len({f["description"] for f in frames})
        trace = json.loads((PROCESSED / day / "reasoner_trace.json").read_text())
        entities = json.loads((PROCESSED / day / "entities.json").read_text())
        out[day] = {
            "frames": len(frames), "distinct_descriptions": distinct,
            "perception_calls": math.ceil(distinct / 25), "reasoner_calls": len(trace),
            "reasoner_prompt_chars": [t.get("prompt_chars", 0) for t in trace],
            "entities": len(entities),
            "ms_per_frame_without_llm": report.get("days", {}).get(day, {}).get("pipeline_ms_per_frame_without_llm"),
        }
    # Real video does not repeat itself the way 156 scripted texts do, so the scripted call count is
    # optimistic. Project from the warehouse clip instead: the cascade's measured send rate, the VLM's
    # images per call (VLM_BATCH in backend/video/process.py) and day1's airborne time at 1 fps.
    bay = PROCESSED / "video_bay" / "meta.json"
    if bay.exists() and "day1" in out:
        m = json.loads(bay.read_text())
        out["video"] = {"clip_frames": m["frames_in"], "clip_fps": m["fps"], "cascade_sent": m["cascade_sent"],
                        "images_per_call": 6, "airborne_s": out["day1"]["frames"] * 5, "sample_fps": 1}
    return out


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    scenarios = [s for s in views.scenarios() if s["id"].startswith("day")]
    write(OUT / "scenarios.json", views.scenarios())
    for s in scenarios:
        sid = s["id"]
        for name in ("alerts", "logs", "entities", "summaries"):
            write(OUT / sid / f"{name}.json", views.load(sid, name))
        write(OUT / sid / "extras.json", views.extras(sid))
        write(OUT / sid / "timeline.json", views.timeline(sid))

    write(OUT / "site.json", json.loads((ROOT / "data" / "site.json").read_text()))
    write(OUT / "rules.json", yaml.safe_load((ROOT / "data" / "rules.yaml").read_text()))
    for src, dst in [("eval_report.json", "eval.json"), ("agent_cache.json", "agent_cache.json"),
                     ("rule_examples.json", "rule_examples.json")]:
        if (PROCESSED / src).exists():
            shutil.copy(PROCESSED / src, OUT / dst)
    shutil.copy(ROOT / "data" / "agent_questions.json", OUT / "agent_questions.json")

    for name in views.VIDEOS:
        if (PROCESSED / name / "meta.json").exists():
            # video.json is the default clip (the page's first fetch); each clip also has its own file.
            if name == views.VIDEOS[0]:
                write(OUT / "video.json", views.video(name))
            write(OUT / f"video_{name}.json", views.video(name))
            shutil.copytree(PROCESSED / "media" / name, OUT / "media" / name, dirs_exist_ok=True)

    write(OUT / "scale.json", scale_numbers())

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"snapshot written to {OUT} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
