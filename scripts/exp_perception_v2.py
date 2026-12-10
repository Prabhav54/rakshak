"""Perception prompt v1 vs v2 on day1 and day2 (never day3, which is held out).

    python -m scripts.exp_perception_v2

v1 numbers come from the committed observations; v2 parses the same descriptions with the same model.
Scored with the corrected metric (attributes only where the text states them). Writes
data/processed/experiments/perception_v1_v2.json.
"""
import json
import os
from pathlib import Path

from backend.core.perception import perceive_texts
from eval.run_eval import perception_accuracy

os.environ["LLM_OFFLINE_ONLY"] = "0"  # run_eval sets it on import; this experiment needs live calls

ROOT = Path(__file__).resolve().parents[1]


def observations(frames, parsed):
    out = []
    for f in frames:
        reading, model = parsed[f["description"]]
        out.append({"frame_id": f["frame_id"], "visibility": reading.visibility,
                    "objects": [o.model_dump() for o in reading.objects], "model": model})
    return out


def main():
    result = {}
    for day in ("day1", "day2"):
        truth = json.loads((ROOT / "data" / "scenarios" / f"{day}.truth.json").read_text())["frames"]
        frames = [json.loads(l) for l in open(ROOT / "data" / "scenarios" / f"{day}.jsonl")]
        texts = {f["frame_id"]: f["description"] for f in frames}
        v1 = json.loads((ROOT / "data" / "processed" / day / "observations.json").read_text())
        v2 = observations(frames, perceive_texts([f["description"] for f in frames], prompt_version="v2"))
        result[day] = {"v1": perception_accuracy(v1, truth, texts), "v2": perception_accuracy(v2, truth, texts),
                       "v2_models": sorted({o["model"] for o in v2})}
        print(day, json.dumps(result[day]))
    out = ROOT / "data" / "processed" / "experiments" / "perception_v1_v2.json"
    out.write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
