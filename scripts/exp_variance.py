"""B5: how much do results move between identical runs? (E12)

    python -m scripts.exp_variance

Runs the full pipeline 3 times per day with the reasoner on Flash-Lite and the reasoner cache skipped
(LLM_SKIP_CACHE), so every reasoner answer is fresh. Perception stays cached on purpose: this measures the
reasoner, the part that decides pattern alerts. Nothing is written to the day folders.
Writes data/processed/experiments/variance.json.
"""
import json
import os
from pathlib import Path

os.environ["LLM_SKIP_CACHE"] = "reasoner,reasoner_focus"

from backend.core.pipeline import DayRun  # noqa: E402
from eval.run_eval import score_alerts  # noqa: E402

os.environ["LLM_OFFLINE_ONLY"] = "0"  # run_eval sets it on import; this needs live calls

ROOT = Path(__file__).resolve().parents[1]
RUNS = 3


def main():
    out = {}
    for day in ("day1", "day3"):
        truth = json.loads((ROOT / "data" / "scenarios" / f"{day}.truth.json").read_text())["expected_alerts"]
        runs = []
        for i in range(RUNS):
            res = DayRun(day, reasoner_chain="fast", verbose=False, write=False).run()
            s = score_alerts(res["alerts"], truth)
            trace = res["reasoner_trace"]
            runs.append({"run": i + 1, "found": s["tp"], "of": len(truth), "false_positives": s["fp"],
                         "duplicates": s["duplicates"], "precision": s["precision"], "recall": s["recall"],
                         "llm_alerts": sum(1 for a in res["alerts"] if a["source"] == "llm"),
                         "found_kinds": sorted(d["kind"] for d in s["details"] if d["found"]),
                         "reasoner_calls_ok": f"{sum(1 for t in trace if t.get('ok'))} of {len(trace)}"})
            print(day, json.dumps(runs[-1]))
        out[day] = runs
    (ROOT / "data" / "processed" / "experiments" / "variance.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
