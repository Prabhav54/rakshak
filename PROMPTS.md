# Claude Code prompts: RAKSHAK (FlytBase Agentic AI assignment)

## Setup: do this once before Prompt 0 (about 30 minutes)

**Install:** Python 3.11+, Node 20+, Git, ffmpeg, and Claude Code (`npm install -g @anthropic-ai/claude-code`).
Check with `python --version`, `node -v`, `ffmpeg -version`, `claude --version`.

**Accounts (all free):** GitHub, Vercel (Hobby), Hugging Face, and Google AI Studio (Gemini key, the
only API key this project uses). Claude Code itself runs on your Claude subscription login; the app
never calls Claude.

**Folder and files:**
```
rakshak/
├── CLAUDE.md                     ← the file I gave you
├── .env                          ← your real keys (never committed)
├── .env.example                  ← same names, empty values (committed)
├── .gitignore                    ← must list .env, node_modules, __pycache__, .venv
└── .claude/
    └── commands/
        └── phase-done.md         ← custom slash command (content below)
```

`.env` / `.env.example`:
```
GEMINI_API_KEY=
# Model IDs: Claude Code fills these in after checking the current Gemini docs
GEMINI_MODEL_PRO=
GEMINI_MODEL_FAST=
GEMINI_MODEL_LITE=
GEMINI_MODEL_EMBED=
LIVE_DAILY_CALL_CAP=200
RATE_LIMIT_PER_HOUR=20
ALLOWED_ORIGIN=http://localhost:3000
```

`.claude/commands/phase-done.md` (type `/phase-done` at the end of each phase):
```
The current phase is finished. Do this, in order:
1. Run the full test suite and show me the summary.
2. Append to docs/PROCESS_LOG.md: phase name, what I asked, what you built, which parts were
   AI-generated vs changed by me, problems hit and how we fixed them, time taken.
3. Append any new decisions to docs/DECISIONS.md and experiments (with real numbers) to docs/EXPERIMENTS.md.
4. List anything I should understand well enough to explain on video, in 3 to 5 plain-English bullets.
5. Commit with a clear message. Don't push unless I say so.
```

**Then:**
```
cd rakshak
git init
claude
```
Inside Claude Code: press **Shift+Tab** until you see "plan mode", then paste Prompt 0.

**Habits that earn marks (20% process + 30% experimentation):**
- Screen-record the first 10 minutes: your own notes, then Prompt 0, then you questioning the plan.
- When Claude gets something wrong and you correct it, screenshot that. It's the best evidence for "how you direct AI".
- Run `/phase-done` after every phase. By the end, `docs/` holds most of your report material.
- Use `/clear` between phases if the context gets long. CLAUDE.md and the docs keep the continuity.

---

How to use the prompts:
1. Create an empty folder `rakshak/`, put `CLAUDE.md` in its root, `git init`, then run `claude` inside it.
2. Press **Shift+Tab** until you're in **plan mode** before pasting each prompt. Read the plan, push back, then approve.
3. Paste prompts **one phase at a time**. Don't paste everything at once: phased prompting is the "how you
   direct AI" story the reviewers want to see.
4. Screenshot or screen-record Prompt 0 and one or two of the later back-and-forths. You'll need them for the
   20% "process" part of the video and the "AI tool usage" section of the report.
5. Rewrite Prompt 0 in your own words before you send it. Keep the structure, but make the voice yours. On
   video, you'll present it as your first prompt.

---

## Prompt 0: Kickoff (plan mode, no code yet)

```
Read CLAUDE.md fully. That file is the project constitution.

Context: I have ~2 days to build a Drone Security Analyst Agent prototype for a FlytBase hiring assignment.
Reviewers only open the deployed link, read my PDF report and watch my video; they don't read code.

Before writing any code, give me:
1. Your understanding of the problem in 5 bullets, and anything in CLAUDE.md you think is wrong,
   risky or over-scoped for 2 days. Be blunt.
2. A build plan split into phases with hour estimates, the critical path, and what we cut first if time runs out.
   Order: data → core pipeline → index → agent → tests/eval → dashboard → deploy. The deployed link must exist
   early as a skeleton (deploy by end of Phase 2) so we never end up with a last-minute deployment problem.
3. Repo layout (backend/, frontend/, data/, prompts/, docs/, tests/).
4. Deployment is decided (free tier: Vercel for the frontend, Hugging Face Spaces Docker for the backend,
   GitHub Actions keep-warm, static snapshot fallback). Check the current HF Spaces sleep, hardware and
   storage rules in their docs, and tell me if anything in that plan won't work.
5. We use ONLY Gemini (free tier, one API key, no Claude API). Different Gemini tiers do different jobs
   (CLAUDE.md §3 table). Look up the current model IDs for Pro / Flash / Flash-Lite / embeddings and their
   free-tier RPM/RPD/TPM limits in the official docs. Estimate how many calls precomputing day1, day2 and the
   video will need, and tell me how we stay under the limits (batching, caching, pacing). Fill .env.example.
6. Top 5 risks and how we mitigate each.

Then create docs/PROCESS_LOG.md, docs/DECISIONS.md and docs/EXPERIMENTS.md with headers only.
Wait for my approval before Phase 1.
```

---

## Prompt 1: Site, scenario and ground truth

```
Phase 1. Plan first, then build.

1. data/site.json: the Maple Residence zones as polygons (local metre grid), dock location, allowlist
   (resident white Tesla Model 3, resident people descriptions), owner context (expected visitors with time
   windows, e.g. pool maintenance 11:00–12:00).
2. A scenario generator (backend/sim/generate_day.py). It must be seeded and reproducible, and it writes
   data/scenarios/day1.jsonl (frames + telemetry) and day1.truth.json (expected entities, events, alerts with
   timestamps) covering ALL 11 storylines in CLAUDE.md §2, plus realistic noise: routine empty frames,
   paraphrased descriptions ("pickup" / "F-150" / "blue truck"), and a few ambiguous frames.
   Patrol missions follow realistic flight phases. Telemetry includes battery drain and wind.
3. A second small scenario (day2) with different timings, so tests aren't overfitted to day1.
4. A tiny CLI to print the day as a readable timeline so I can sanity-check it.

Show me 15 sample frames and the truth file summary before moving on. Log to PROCESS_LOG.md.
```

## Prompt 2: Core pipeline (perception → memory → events → alerts) + skeleton deploy

```
Phase 2. Plan first.

Build backend/core/:
- perception.py: a scripted-text adapter that turns each frame description into an Observation via the LLM, using
  structured JSON output validated with Pydantic, temperature 0, a disk cache, and a regex fallback parser if
  the LLM fails. Prompt lives in prompts/perception_v1.md.
- fusion.py: telemetry → zone (point-in-polygon on the camera footprint centre), plus flight-safety checks.
- memory.py: the entity tracker with attribute-based re-identification (explain the matching score in
  comments). Handle "same blue F150 seen again after leaving". Allowlist marks known entities.
- events.py: ENTER / EXIT / DWELL / RESTRICTED_ZONE / OBJECT_LEFT / OBJECT_REMOVED / STATE_CHANGE.
- rules/: a YAML rule DSL + engine (class, zone, time window, dwell, count, allowlist, severity, cooldown/dedup).
  Write the initial rules file WITH AI generation and record that in PROCESS_LOG.md as the AI-generated
  component.
- reasoner.py: an LLM reasoner that runs every N events over the rolling memory window, emits alerts with
  evidence frame IDs, confidence and a recommendation, and can't downgrade a CRITICAL rule alert.
- actions.py: a simulated "dispatch verification flight" that schedules a follow-up mission.
- summaries.py: hierarchical summaries (5-min window → mission → day) and the one-sentence summary.
- Output exactly in the brief's formats: "Blue Ford F150 spotted at garage, 12:00." and
  "Person loitering at main gate, 00:01."

Run the full day1 scenario end to end and print the log lines and alerts.
Then deploy a SKELETON so the deployed link exists from today:
- backend/Dockerfile for Hugging Face Spaces (Docker SDK, port 7860, non-root user, processed data baked in),
  and the Space README front-matter it needs. Endpoints: /api/health and /api/alerts.
- frontend/: a Next.js page titled RAKSHAK that lists alerts with the CLAUDE.md §6 design tokens, reads
  NEXT_PUBLIC_API_URL, and falls back to frontend/public/snapshot/alerts.json.
- .github/workflows/keepwarm.yml: a cron ping to the Space's /api/health.
- Give me the exact click-by-click steps I need to do myself (create the Space, add secrets, connect the
  repo to Vercel, set env vars). Don't do anything that needs my login.
```

## Prompt 3: Frame index + query

```
Phase 3. Plan first.

- SQLite schema for frames, observations, entities, events, alerts and log lines, with FTS5 over descriptions
  and embeddings (BLOB) for semantic search.
- A query API: by time range, object class (with synonyms: truck ≈ pickup ≈ F150), zone or entity, and
  free text. "show all truck events" must work verbatim and return frames with timestamps.
- Endpoints: /api/frames, /api/query, /api/entities/{id}, /api/timeline.
- Note in DECISIONS.md why SQLite+FTS5+numpy now, and what replaces it at scale (Postgres+pgvector / LanceDB /
  Milvus, object storage for frames, time-partitioning).
```

## Prompt 4: Real video track (VLM)

```
Phase 4. Plan first.

- I'll put 1–3 royalty-free drone clips in data/videos/ (sources in SOURCES.md). If I haven't, suggest specific
  clips I could download and tell me what makes a clip good for this demo (property, vehicles, people, gate).
- Extract frames at 1 fps with ffmpeg, plus a cheap motion/change score per frame. Only send changed frames to
  the VLM (cascade). Record how many VLM calls the cascade saved.
- VLM → the same Observation schema (prompts/vlm_frame_v1.md). Pair the clip with synthetic telemetry and run the
  same pipeline.
- Produce the one-sentence video summary and save everything in data/processed/video_*/.
- Experiment: compare 2 prompt versions (v1 free text → v2 structured with attribute checklist) on 20 frames, and
  log the differences in EXPERIMENTS.md with examples.
```

## Prompt 5: Analyst agent (follow-up questions) + NL→rule compiler

```
Phase 5. Plan first.

- Agent loop per CLAUDE.md §3 with tools: query_index, semantic_search, get_entity, get_timeline,
  get_summary, list_alerts, dispatch_verification. Answers must cite frame IDs. Return a full trace
  (steps, tool args, latency, tokens).
- It must handle: "What objects were in the video?", "How many times did the blue F150 enter today?",
  "Anything suspicious after 10pm?", "Why did you raise alert A-7?", "Was the package collected by a resident?",
  "Summarise the day in one sentence."
- Guardrails: if the evidence is insufficient, say so and suggest a re-scan; never invent frames.
- NL→rule compiler: English → YAML rule (schema-validated) → diff → approve → backtest over stored history
  ("would have fired N times").
- Endpoints /api/ask and /api/rules/compile, /api/rules/backtest, with rate limiting and a response cache.
```

## Prompt 6: Tests + evaluation harness (shown in the UI)

```
Phase 6. Plan first.

- pytest: unit tests (zone mapping, re-ID, each rule type, dedup/cooldown, allowlist suppression) and scenario
  tests named like the brief: test_truck_logged_correctly, test_alert_raised_at_midnight,
  test_f150_entered_twice, test_package_theft_detected_by_reasoner, test_animal_does_not_alert,
  test_expected_visitor_not_alerted, test_low_battery_triggers_rth, test_smoke_raises_emergency,
  test_low_visibility_requests_rescan.
- Robustness tests: paraphrased/noisy/typo descriptions, out-of-order frames, missing telemetry, a burst of 500
  frames (latency).
- eval/run_eval.py: score alerts vs truth for day1 AND day2 (precision, recall, F1, time-to-alert), with
  ablation rules-only vs rules+LLM, and write data/processed/eval_report.json + pytest JSON results.
- Never hand-edit the numbers. If something fails, tell me. Don't tune the test to pass.
```

## Prompt 7: Dashboard

```
Phase 7. Plan first; show me a wireframe (ASCII is fine) of each page before building.

Build all pages in CLAUDE.md §5 with the design system in §6 (dark FlytBase console look, orange #D95B28,
Geist Sans/Mono, Lora italic accent word, dotted grid). Requirements:
- Mission Control replay: animated drone path on the SVG site map, frame card, telemetry strip, alert toasts,
  speed control and scrubber. Demo-friendly: a "Jump to incident" menu (midnight loiterer, package theft,
  smoke).
- Every alert links to its evidence frames; every agent answer links to cited frames.
- The Evaluation page renders eval_report.json and the pytest results.
- The "How it works" page has the architecture diagram (SVG or Mermaid) and the scaling notes.
- A static snapshot fallback: if the API is unreachable, pages use the bundled JSON and show a small
  "offline snapshot" badge.
- No FlytBase logo or wordmark; add the footer disclaimer from CLAUDE.md.
Then run an accessibility pass (contrast, focus, keyboard) and fix issues.
```

## Prompt 8: Deploy + harden

```
Phase 8. Plan first.

- Production deploy of the frontend (Vercel) and backend (HF Space). Set env vars, CORS limited to the
  Vercel domain, per-IP rate limit, LLM response cache, LIVE_DAILY_CALL_CAP with the Flash → Flash-Lite → cached-answer fallback, a
  graceful quota-exhausted message, and /api/health.
- Regenerate frontend/public/snapshot/ from the final data, including ~15 canned agent Q&As, so the site fully
  works even if the Space is asleep. Test this by pointing NEXT_PUBLIC_API_URL at a dead URL.
- Run the Spaces cold-start check: how long the first request takes after the Space wakes up.
- Smoke-test the live URLs: every page, the "show all truck events" query, 5 agent questions, the NL→rule
  compiler. Report latency.
- Write docs/DEMO_SCRIPT.md: the click path for a 4-minute demo with timestamps.
- Write docs/REPORT_FACTS.md: every number, sample output, screenshot path and decision I'll need for the
  report, pulled from the real runs.
```

## Prompt 9: Report draft (after the deploy is final)

```
Using docs/PROCESS_LOG.md, DECISIONS.md, EXPERIMENTS.md, REPORT_FACTS.md and eval_report.json, draft
docs/REPORT.md (I'll rewrite it in my own voice and export to PDF). Sections: 1 Summary + 3 links,
2 Feature spec (owner value + 3 key requirements), 3 Architecture (diagram + data flow), 4 Design decisions &
tool choices with the alternatives considered, 5 Assumptions (dataset, models, property, ops model),
6 Experiments (what I tried, what failed, ablations), 7 Testing & results (metrics table, real sample outputs,
emergency scenarios), 8 Scalability (1 dock → 1,000 docks: streaming, edge cascade, memory tiers, cost per
dock-day with stated assumptions), 9 How I used AI tools (specific), 10 Limitations & next steps,
11 What was new to me. Max ~8 pages. Flag anything you're not sure is true.
```
