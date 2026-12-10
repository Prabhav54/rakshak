# RAKSHAK: drone security analyst agent

An agent that watches a property through a docked drone's frames and telemetry, remembers who and what it
saw, raises alerts, and answers questions about the day. Built by Prabhav Khare for the FlytBase Agentic
AI Engineer assignment. Not an official FlytBase product. The property, people and events are simulated;
the real-video clip is CC BY 3.0 (see `data/videos/SOURCES.md`).

- **Live dashboard:** https://rakshak-agent.vercel.app
- **API:** https://rakshak-api-lilac.vercel.app/api/health (FastAPI on Vercel; `/docs` lists every route)
- Report: `docs/report/RAKSHAK_report.pdf` · Experiments: `docs/EXPERIMENTS.md` · Decisions: `docs/DECISIONS.md` ·
  Process log: `docs/PROCESS_LOG.md`

## How it works

```
telemetry + frames → perception → observations → entity memory → events → rules + LLM reasoner → alerts → actions
                      (Gemini /      (stored)       (re-ID by        (enter, exit,  (Brain 1 / Brain 2)      (verify,
                       regex / VLM)                  attributes)      dwell, …)                                rescan, notify)
```

- **Brain 1:** YAML rules (`data/rules.yaml`), drafted by Gemini (`data/rules.draft.yaml`) and reviewed by hand.
- **Brain 2:** a Gemini reasoner that reads the compact memory once per patrol and can only *add* alerts,
  with real frame IDs as evidence.
- **Frame index:** SQLite with FTS5 and Gemini embeddings. Ask it things like "show all truck events".
- **Analyst agent:** a plain function-calling loop over 10 tools; citations are checked against the index.

## Run it locally

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Python 3.12/3.13
cp .env.example .env                                                     # add GEMINI_API_KEY
python -m backend.core.pipeline day1        # perceive, remember, alert (cached LLM calls replay instantly)
python -m backend.index.build               # frame index
python -m eval.run_eval                     # scores vs ground truth + pytest
uvicorn backend.app.main:app --port 7860
cd frontend && npm install && NEXT_PUBLIC_API_URL=http://localhost:7860 npm run dev
```

Real-video processing needs `requirements-offline.txt` (transformers, DETR, CLIP, ffmpeg).
