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

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"snapshot written to {OUT} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
