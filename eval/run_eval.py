"""Score the agent against the scripted ground truth and write data/processed/eval_report.json.

    python -m eval.run_eval

Never calls Gemini: the full run is read from data/processed/<day>/ (what the app shows), and the
ablations replay the same day with the LLM switched off or answered from cache.

Alert matching: a truth alert is found if the agent raised the same kind within its time window
(1 min early to 2 min late allowed). Extra alerts of a kind that was already matched are counted as
duplicates, other unmatched alerts as false positives.
"""
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

os.environ["LLM_OFFLINE_ONLY"] = "1"

from backend.core.clock import to_sec  # noqa: E402
from backend.core.perception import regex_parse  # noqa: E402
from backend.core.pipeline import DayRun  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
SCEN = ROOT / "data" / "scenarios"


def candidates(alerts: list[dict]):
    """Each alert, plus each escalation step on its thread (an escalated alert stands for both kinds)."""
    for a in alerts:
        yield a, a["kind"], a["sec"]
        for step in a.get("thread", []):
            if step.get("kind") and step["kind"] != a["kind"]:
                yield a, step["kind"], step["sec"]


def score_alerts(alerts: list[dict], truth: list[dict]) -> dict:
    matched, details, used, used_steps = set(), [], set(), set()
    for t in truth:
        lo, hi = to_sec(t["window"][0]) - 60, to_sec(t["window"][1]) + 120
        hit_at = next(((a, sec) for a, kind, sec in candidates(alerts) if kind == t["kind"] and lo <= sec <= hi
                       and (a["alert_id"], kind) not in used_steps), None)
        hit = hit_at and dict(hit_at[0], sec=hit_at[1], ts=hit_at[0]["ts"][:11] + f"{hit_at[1] // 3600:02d}:{hit_at[1] % 3600 // 60:02d}")
        if hit:
            used.add(hit["alert_id"])
            used_steps.add((hit["alert_id"], t["kind"]))
            matched.add(t["kind"])
        details.append({"kind": t["kind"], "expected_window": f"{t['window'][0]}-{t['window'][1]}", "via": t["via"],
                        "expected_severity": t["severity"], "found": bool(hit),
                        "alert_id": hit and hit["alert_id"], "at": hit and hit["ts"][11:16],
                        "severity": hit and hit["severity"], "source": hit and hit["source"],
                        "delay_s": hit and max(0, hit["sec"] - to_sec(t["window"][0])),
                        "message": hit and hit["message"]})
    extra = [a for a in alerts if a["alert_id"] not in used]
    dups = [a for a in extra if a["kind"] in matched]
    fps = [a for a in extra if a["kind"] not in matched]
    tp = len(used_steps)
    p = tp / (tp + len(fps)) if tp + len(fps) else 0
    r = tp / len(truth) if truth else 0
    f1 = 2 * p * r / (p + r) if p + r else 0
    delays = [d["delay_s"] for d in details if d["found"]]
    return {"tp": tp, "fn": len(truth) - tp, "fp": len(fps), "duplicates": len(dups), "precision": round(p, 3),
            "recall": round(r, 3), "f1": round(f1, 3), "severity_agreement": round(
                sum(d["found"] and d["severity"] == d["expected_severity"] for d in details) / max(1, tp), 3),
            "mean_time_to_alert_s": round(sum(delays) / len(delays), 1) if delays else None,
            "details": details,
            "false_positives": [{"id": a["alert_id"], "at": a["ts"][11:16], "kind": a["kind"], "message": a["message"],
                                 "source": a["source"]} for a in fps],
            "duplicate_alerts": [{"id": a["alert_id"], "at": a["ts"][11:16], "message": a["message"]} for a in dups]}


FIXTURES = {"gate", "garage door", "dock lid", "pool cover"}  # pool cover added when v2 began reporting "cover off"


def stated(attr: str, value: str, text: str, obj: dict) -> bool:
    """Is this attribute actually in the frame's text? The truth file carries an actor's attributes on
    every frame, but "a blue pickup truck" does not say Ford, and the prompt says never guess."""
    text = text.lower().replace("-", "")
    if value.lower() in text:
        return True
    return attr == "make" and bool(obj.get("model")) and obj["model"].lower().replace("-", "") in text


def perception_accuracy(observations: list[dict], truth_frames: dict, texts: dict | None = None) -> dict:
    """Per truth object: did perception find something of the same kind, and get colour/make/clothing right?
    With texts (frame id -> description), attributes are only scored where the text states them, and a
    gate / garage door / dock lid reported with a state the truth leaves out counts as a fixture report,
    not a spurious object (v2 of this metric; v1 numbers are kept in the report for comparison)."""
    stats = defaultdict(lambda: [0, 0])
    for o in observations:
        t = truth_frames.get(o["frame_id"])
        if not t or o["visibility"] == "poor":
            continue
        text = (texts or {}).get(o["frame_id"], "")
        preds = list(o["objects"])
        for obj in t["objects"]:
            match = next((p for p in preds if p["kind"] == obj["kind"]), None)
            stats["object found"][1] += 1
            if not match:
                continue
            preds.remove(match)
            stats["object found"][0] += 1
            for attr in ("color", "make", "clothing"):
                if obj.get(attr) and (texts is None or stated(attr, obj[attr], text, obj)):
                    stats[attr][1] += 1
                    got = (match.get(attr) or "").lower()
                    stats[attr][0] += int(bool(got) and (obj[attr].lower() in got or got in obj[attr].lower()))
        if texts is not None:
            fixture = [p for p in preds if p["label"] in FIXTURES and p.get("state")]
            stats["fixture state reports"][0] += len(fixture)
            preds = [p for p in preds if p not in fixture]
        stats["spurious objects"][0] += len(preds)
    return {k: (round(v[0] / v[1], 3) if v[1] else v[0]) for k, v in stats.items()} |            {"truth_objects": stats["object found"][1]}


def regex_observations(frames: list[dict]) -> list[dict]:
    out = []
    for f in frames:
        r = regex_parse(f["frame_id"], f["description"])
        out.append({"frame_id": f["frame_id"], "visibility": r.visibility, "objects": [o.model_dump() for o in r.objects]})
    return out


def entity_facts(result: dict, truth: dict) -> list[dict]:
    facts = []
    f150 = next((e for e in result["entities"] if "f150" in e["name"].lower().replace("-", "")), None)
    facts.append({"fact": "Blue F150 entries", "expected": truth["facts"].get("f150_entries"),
                  "got": len(f150["entries"]) if f150 else 0})
    if "sedan_passes" in truth["facts"]:
        grey = [e for e in result["entities"] if e["kind"] == "vehicle" and "grey" in e["name"].lower()]
        facts.append({"fact": "Grey sedan tracked as one entity", "expected": 1, "got": len(grey)})
    for f in facts:
        f["ok"] = f["expected"] == f["got"]
    return facts


def llm_usage() -> dict:
    path = PROCESSED / "llm_calls.jsonl"
    rows = [json.loads(l) for l in open(path)] if path.exists() else []
    jobs = defaultdict(lambda: {"calls": 0, "cached": 0, "errors": 0, "latency": [], "in": 0, "out": 0, "models": set()})
    for r in rows:
        j = jobs[r["job"]]
        if r.get("cached"):
            j["cached"] += 1
            continue
        if not r.get("ok"):
            j["errors"] += 1
            continue
        j["calls"] += 1
        j["latency"].append(r.get("latency_ms") or 0)
        j["in"] += r.get("in_tokens") or 0
        j["out"] += r.get("out_tokens") or 0
        j["models"].add(r["model"])
    out = {}
    for name, j in jobs.items():
        lat = sorted(j["latency"])
        out[name] = {"calls": j["calls"], "cache_hits": j["cached"], "errors": j["errors"], "models": sorted(j["models"]),
                     "median_latency_ms": lat[len(lat) // 2] if lat else None, "max_latency_ms": lat[-1] if lat else None,
                     "input_tokens": j["in"], "output_tokens": j["out"]}
    return out


def latency_by_model() -> list[dict]:
    """Median latency of real (not cached) successful calls, per job and model."""
    groups: dict[tuple, list[int]] = {}
    for line in open(PROCESSED / "llm_calls.jsonl"):
        c = json.loads(line)
        if c.get("ok") and not c.get("cached") and c.get("latency_ms"):
            groups.setdefault((c["job"], c["model"]), []).append(c["latency_ms"])
    return [{"job": j, "model": m, "calls": len(v), "median_ms": sorted(v)[len(v) // 2]}
            for (j, m), v in sorted(groups.items())]


def experiments() -> dict:
    """Before/after scores for fixes found while building, from outputs saved before each fix."""
    exp = PROCESSED / "experiments"
    out = {}
    before = [("day2", "day2_alerts_before_owner_note_and_dedup.json",
               "Day 2 before reasoner de-dup by entity and the handyman owner note")]
    for day, name, label in before:
        if (exp / name).exists():
            truth = json.loads((SCEN / f"{day}.truth.json").read_text())["expected_alerts"]
            s = score_alerts(json.loads((exp / name).read_text()), truth)
            out[label] = {k: s[k] for k in ("tp", "fn", "fp", "precision", "recall", "f1")} | {
                "false_positives": [x["message"] for x in s["false_positives"]]}
    if (exp / "day1_entities_before_entry_fix.json").exists():
        f150 = next(e for e in json.loads((exp / "day1_entities_before_entry_fix.json").read_text())
                    if e["name"].startswith("Blue Ford"))
        out["Blue F150 entries on day 1 before the entry fix (expected 2)"] = len(f150["entries"])
    if (exp / "vlm_prompts.json").exists():
        v = json.loads((exp / "vlm_prompts.json").read_text())
        out["Vision prompt v1 vs v2 (agreement with DETR, 18 real frames)"] = {
            k: {m: x for m, x in v[k].items() if m != "examples"} for k in ("v1", "v2")}
    return out


def score_video(name: str = "video_bay") -> dict | None:
    """The real clip against its hand-written truth (data/videos/<name>.truth.json): alerts by kind
    within a window in seconds, and the entity count. Small (2 alerts), so it is a check, not a statistic."""
    truth_path = ROOT / "data" / "videos" / f"{name}.truth.json"
    if not truth_path.exists() or not (PROCESSED / name / "alerts.json").exists():
        return None
    truth = json.loads(truth_path.read_text())
    alerts = json.loads((PROCESSED / name / "alerts.json").read_text())
    start = json.loads((PROCESSED / name / "frames.json").read_text())[0]["sec"]
    found, used = [], set()
    for t in truth["expected_alerts"]:
        lo, hi = t["window_s"]
        hit = next((a for a in alerts if a["kind"] == t["kind"] and lo - 1 <= a["sec"] - start <= hi + 1
                    and a["alert_id"] not in used), None)
        if hit:
            used.add(hit["alert_id"])
        found.append({"kind": t["kind"], "window_s": t["window_s"], "found": bool(hit),
                      "at_s": hit["sec"] - start if hit else None})
    extra = [{"kind": a["kind"], "message": a["message"]} for a in alerts if a["alert_id"] not in used]
    tp = sum(f["found"] for f in found)
    entities = json.loads((PROCESSED / name / "entities.json").read_text())
    expected = sum(e.get("count", 1) for e in truth["entities"]) - sum(1 for e in truth["entities"] if "count_min" in e) + 1
    return {"alerts": found, "false_positives": extra,
            "precision": round(tp / (tp + len(extra)), 3) if alerts else None,
            "recall": round(tp / len(found), 3) if found else None,
            "entities_expected": expected, "entities_found": len(entities),
            "entity_names": [e["name"] for e in entities], "truth_note": truth["written"]}


def cold_variant(day: str, truth: dict) -> dict:
    """Day3's first run, before anything was changed after seeing it: the held-out number (E10)."""
    cold = PROCESSED / "experiments" / f"{day}_cold" / "alerts.json"
    if not cold.exists():
        return {}
    out = {}
    # While the shipped day is still the cold run, a separate row would only repeat it.
    if cold.read_text() != (PROCESSED / day / "alerts.json").read_text():
        out["first cold run (re-ID v1)"] = score_alerts(json.loads(cold.read_text()), truth["expected_alerts"])
    rerun = PROCESSED / "experiments" / f"{day}_reid2" / "alerts.json"
    if rerun.exists():
        out["rerun after re-ID fix (3.6-flash)"] = score_alerts(json.loads(rerun.read_text()), truth["expected_alerts"])
    v4 = PROCESSED / "experiments" / f"{day}_v4" / "alerts.json"
    if v4.exists():  # not unseen any more: v4 was built after looking at day3's misses
        out["after v4 fixes (3.5-flash-lite)"] = score_alerts(json.loads(v4.read_text()), truth["expected_alerts"])
    return out


def run_pytest() -> dict:
    xml = PROCESSED / "pytest.xml"
    t0 = time.time()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"],
                          cwd=ROOT, capture_output=True, text=True)
    tests = []
    for case in ET.parse(xml).getroot().iter("testcase"):
        status = "passed"
        msg = ""
        for child in case:
            if child.tag in ("failure", "error"):
                status, msg = "failed", (child.get("message") or "")[:200]
            elif child.tag == "skipped":
                status, msg = "skipped", (child.get("message") or "")[:200]
        tests.append({"file": case.get("classname", "").split(".")[-1], "name": case.get("name"), "status": status,
                      "time_s": round(float(case.get("time", 0)), 3), "message": msg})
    return {"passed": sum(t["status"] == "passed" for t in tests), "failed": sum(t["status"] == "failed" for t in tests),
            "skipped": sum(t["status"] == "skipped" for t in tests), "duration_s": round(time.time() - t0, 1),
            "summary_line": proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "", "tests": tests}


def main():
    report = {"generated_at": time.strftime("%Y-%m-%d %H:%M"), "days": {}}
    for day in ("day1", "day2", "day3"):
        if not (PROCESSED / day / "alerts.json").exists():
            continue
        truth = json.loads((SCEN / f"{day}.truth.json").read_text())
        full = {k: json.loads((PROCESSED / day / f"{k}.json").read_text())
                for k in ("alerts", "entities", "observations", "frames", "meta")}
        t0 = time.time()
        rules_only = DayRun(day, use_reasoner=False, verbose=False, write=False).run()
        no_llm = DayRun(day, use_llm=False, verbose=False, write=False).run()
        ms_per_frame = (time.time() - t0) * 1000 / (2 * len(rules_only["frames"]))
        # Same day, reasoner on Flash-Lite instead of the strongest Flash: does the reasoner need it?
        lite = DayRun(day, reasoner_chain="fast", verbose=False, write=False).run()
        frames = [json.loads(l) for l in open(SCEN / f"{day}.jsonl")]
        texts = {f["frame_id"]: f["description"] for f in frames}
        report["days"][day] = {
            "truth_alerts": len(truth["expected_alerts"]),
            # A cached-only eval run cannot call the model; this shows the variant really used its reasoner.
            "flash_lite_reasoner_calls_ok": f"{sum(1 for t in lite['reasoner_trace'] if t.get('ok'))} of {len(lite['reasoner_trace'])}",
            "variants": {
                "rules + LLM reasoner (shipped)": score_alerts(full["alerts"], truth["expected_alerts"]),
                "rules + Flash-Lite reasoner": score_alerts(lite["alerts"], truth["expected_alerts"]),
                "rules only (LLM perception)": score_alerts(rules_only["alerts"], truth["expected_alerts"]),
                "no LLM at all (regex perception)": score_alerts(no_llm["alerts"], truth["expected_alerts"]),
            } | cold_variant(day, truth),
            "perception": {
                "LLM (" + ", ".join(k for k in full["meta"]["perceived_by"] if k != "regex") + ")":
                    perception_accuracy(full["observations"], truth["frames"], texts),
                "regex fallback": perception_accuracy(regex_observations(frames), truth["frames"], texts),
            },
            # The first metric scored attributes the text never stated and counted mentioned fixtures as spurious.
            "perception_old_metric": perception_accuracy(full["observations"], truth["frames"]),
            "entity_facts": entity_facts(full, truth),
            "must_not_alert": truth["must_not_alert"],
            "pipeline_ms_per_frame_without_llm": round(ms_per_frame, 3),
            "frames": full["meta"]["frames_processed"],
        }
        print(day, {k: (v["precision"], v["recall"], v["f1"]) for k, v in report["days"][day]["variants"].items()})
    report["llm_usage"] = llm_usage()
    report["latency_by_model"] = latency_by_model()
    video = PROCESSED / "video_oakpark" / "meta.json"
    if video.exists():
        report["video"] = json.loads(video.read_text())
    report["video_bay"] = score_video("video_bay")
    report["experiments"] = experiments()
    report["pytest"] = run_pytest()
    print("pytest:", report["pytest"]["summary_line"])
    (PROCESSED / "eval_report.json").write_text(json.dumps(report, indent=1, default=list))


if __name__ == "__main__":
    main()
