"""Run the sample clips through the uploaded-video analyser and save the results next to them.

The upload page analyses samples live like any upload; if every model is busy it shows this saved
result instead, labelled as saved, so a visitor always sees what the analyser does.

    python -m scripts.build_clip_samples
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg

from backend.video import clip

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "public" / "samples" / "clips"
# name -> (time of day it is presented as, label)
SAMPLES = json.loads((OUT / "samples.json").read_text())


def keyframes(video: Path, n: int = 16):
    d = Path(tempfile.mkdtemp())
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(video), "-vf",
                    "fps=2,scale=640:-2", "-q:v", "6", str(d / "f%04d.jpg")], check=True)
    ps = sorted(d.glob("*.jpg"))
    n = min(n, len(ps))
    pick = [ps[round(i * (len(ps) - 1) / max(1, n - 1))] for i in range(n)]
    return [((int(p.stem[1:]) - 1) / 2, p.read_bytes()) for p in pick], len(ps) / 2


for s in SAMPLES:
    if len(sys.argv) > 1 and s["id"] not in sys.argv[1:]:
        continue
    frames, duration = keyframes(OUT / f"{s['id']}.mp4")
    out = clip.analyse(frames, duration, s["time"], s.get("place", ""))
    (OUT / f"{s['id']}.json").write_text(json.dumps(out, indent=1))
    print(s["id"], out["level"], [a["message"] for a in out["alerts"]])
