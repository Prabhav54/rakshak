# CLAUDE.md — RAKSHAK: Drone Security Analyst Agent

> Project memory for Claude Code. Read this fully before every task. If anything here conflicts with a later
> instruction from me in chat, ask before deviating. Product name: **RAKSHAK** (Hindi: "protector").
> Use "RAKSHAK" in the UI, page titles and report. Tagline idea: "An agent that watches the property and remembers what it saw."

## Decisions already made (don't re-open unless something breaks)
- **LLM provider: Google Gemini only** (one `GEMINI_API_KEY`, free tier). There is no Claude/Anthropic API key,
  so don't add the Anthropic SDK or any Claude API calls (Claude Code is only the coding assistant).
  Different Gemini models do different jobs (§3). Every call goes through one adapter with a model fallback
  chain and caching, because free-tier rate limits are the main risk.
- **Hosting: free tier only.** Frontend on Vercel (Hobby). Python backend on Hugging Face Spaces (Docker, free
  CPU). Keep it awake with a scheduled GitHub Actions ping. The frontend ships a static snapshot so the
  app still works if the backend is asleep or down.
- **Design: dark FlytBase console style** (§6).

### Revised 2026-12-09 after checking real quotas (these override §3 where they differ)
- Free-tier limits seen in AI Studio for this key: every 3.x **Flash** model = 5 RPM / **20 RPD** each;
  **Flash-Lite** (3.1, 3.5) = 15 RPM / 500 RPD each; Gemini embeddings = 100 RPM / 1K RPD. **Pro = 0** (no free tier).
- Hugging Face Inference Providers gives free accounts **no** monthly credits, so we do NOT call HF APIs.
  Instead we run small open HF models **ourselves** (free, no quota, works offline in the Space):
  `sentence-transformers/all-MiniLM-L6-v2` for semantic search, `openai/clip-vit-base-patch32` for
  text→video-frame search, `facebook/detr-resnet-50` as the cheap detector stage of the video cascade.
- Gemini jobs: Flash-Lite (`gemini-3.1-flash-lite`, fallback `gemini-3.5-flash-lite`) for text perception,
  live agent chat and the rule compiler. Strongest Flash (`gemini-3.8-flash`, fallbacks `gemini-3.6-flash`,
  `gemini-3-flash`) for the offline reasoner and the video VLM, sending many frames per request to fit 20 RPD.
- Local Python 3.13 venv; Docker image uses Python 3.12. ffmpeg comes from the `imageio-ffmpeg` pip package.
- Code style: plain, readable, few comments that explain *why*; no emoji, no banner comments, no
  over-abstraction. It should read like a careful engineer wrote it.
- Footer: FlytBase-style footer layout (mono "2026 RAKSHAK" line, link columns, a giant faint **RAKSHAK**
  wordmark across the bottom). Never the FlytBase wordmark. Credit: "Built by Prabhav Khare".

### Revised 2026-12-10 at deploy time
- HF Docker Spaces showed as paid, so (my choice) the API runs on **Vercel** too: a second project at the
  repo root (`app.py`, `vercel.json`); the dashboard project uses root `frontend/`. No keep-warm job.
- Meaning search uses **Gemini embeddings** (`gemini-embedding-001`, 768-d) instead of MiniLM (see D11).

## 0. Why this project exists (read first)

This is a 2-day hiring assignment for the **Agentic AI Engineer** role at FlytBase (drone autonomy platform,
docks, live video + telemetry). Reviewers **open the deployed link, read a PDF report, and watch a 5-minute
voice-over video. They do NOT read the code.** So:

- **Everything that matters must be visible in the deployed UI** (including tests, eval metrics, agent traces,
  architecture). If a feature isn't visible, it doesn't exist for the grader.
- The demo must **never break** while they review: graceful fallbacks, cached results, rate limits.
- I (the human) must be able to **explain every component** in the video. Prefer simple, explicit code over
  clever abstractions. No magic frameworks I can't explain in one sentence.

### Grading rubric (optimise for this, in this order)
| Weight | Criterion | What it means for us |
|---|---|---|
| 30% | Experimentation & innovation | A fresh approach + documented experiments (what we tried, what failed, ablations) |
| 25% | Correctness & model performance | Meaningful frame descriptions, relevant alerts AND recommendations |
| 25% | Reasoning & scalability | Context kept and used across the WHOLE video/day; a real scaling story |
| 20% | Documentation & process | Clear report, design explained, visible process |

### Hard requirements from the brief (all must be demonstrably met)
1. Process **simulated drone telemetry and video frames** (text frame descriptions like "Frame 1: blue truck at gate", telemetry like "Time 00:01, location: gate").
2. Analyse frames → identify **objects and events** (vehicles, people), **log with context**.
3. Raise **security and safety alerts** from rules we define.
4. **Frame-by-frame index** (DB/search) queryable **by time or by object** ("show all truck events").
5. **Tests** e.g. "truck logged correctly", "alert raised at midnight".
6. At least one component **AI-generated** (alert rules / detection logic) — record which in `docs/PROCESS_LOG.md`.
7. Output formats exactly in this style:
   - Log: `Blue Ford F150 spotted at garage, 12:00.`
   - Alert: `Person loitering at main gate, 00:01.`
   - Index query: `show all truck events` → list of indexed frames.

### Brownie points (all planned)
- Good-looking dashboard (logs, alerts, indexed frames, easy to navigate).
- One-sentence AI **video summary** of a real chosen video.
- **Follow-up questions** ("What objects were in the video?") answered by the agent.

## 1. Core idea (the "unique" part — protect it)

**Event-sourced site memory + two-brain alerting + closed-loop agent.**

```
Telemetry ─┐
           ├─► Perception ─► Observations ─► Entity Memory ─► Events ─► Alerting ─► Actions/Recommendations
Frames ────┘   (text or VLM)  (structured)   (track + re-ID)   (enter/exit/ (rules +     (notify, dispatch
                                                               dwell/etc.)   LLM reasoner) verification flight)
                         every layer is persisted + indexed + queryable + shown in the UI
```

1. **Perception adapter**: two interchangeable sources produce the SAME `Observation` schema:
   (a) text frame descriptions from the scripted scenario, parsed by an LLM into structured JSON;
   (b) real video frames (sampled with ffmpeg) described by a VLM into the same JSON. Downstream code never
   knows which source it came from.
2. **Telemetry fusion**: drone GPS/altitude/heading + camera footprint → which **zone** of the property the
   frame shows (geofence polygons). Telemetry also drives **flight-safety alerts** (battery, wind, geofence, GPS loss).
3. **Entity memory (the context engine)**: objects are tracked across frames and re-identified by attributes
   (class, colour, make/model, clothing, plate if visible) → stable IDs like `V-003 blue Ford F150`. This is what
   makes "the blue F150 entered **twice** today" and "same unknown sedan passed 3 times" possible.
4. **Events**: derived from entity state changes — `ENTER`, `EXIT`, `DWELL`, `APPEAR_IN_RESTRICTED_ZONE`,
   `OBJECT_LEFT`, `OBJECT_REMOVED`, `STATE_CHANGE` (gate opened/closed), etc.
5. **Two-brain alerting**:
   - **Brain 1 — deterministic rules** (YAML DSL: class + zone + time window + dwell + count + allowlist).
     Fast, auditable, cannot be overridden by the LLM for CRITICAL rules (safety by design).
   - **Brain 2 — LLM reasoner** over the rolling memory (entities, events, owner context like expected visitors).
     Catches multi-step patterns rules miss (package delivered 14:10, picked up by an unknown person 15:30 →
     possible theft; car casing the street). Every LLM alert must cite evidence frame IDs and give a confidence
     and a **recommended action**.
6. **Closed loop**: alerts produce recommendations and simulated actions (e.g. "dispatch verification flight to
   main gate" → creates a follow-up mission whose frames confirm or clear the alert). Human-in-the-loop:
   acknowledge / dismiss / mark false positive in UI.
7. **Hierarchical memory for long context**: frame → 5-minute window summary → mission summary → daily
   digest. The agent answers questions from the right level instead of stuffing all frames in context.
   This is our scalability story for 24/7 video.
8. **Natural-language → rule compiler** (agentic + HITL): owner types "alert me if anyone is near the pool after
   10pm" → LLM emits a rule in our YAML schema → schema-validated → shown as a diff for approval → becomes live
   → re-run over history ("this rule would have fired 2 times yesterday").

## 2. Data & scenario

- **Property**: fictional "Maple Residence" (do not use real addresses). Zones: `main_gate`, `driveway`,
  `garage`, `front_porch`, `backyard`, `pool`, `perimeter_fence_north/east/south/west`, `street`, `dock`.
  Define zones as polygons in a local metre grid in `data/site.json`; the UI draws them as an SVG site plan.
- **Operating model** (realistic for FlytBase docks): the drone lives in a dock and flies **scheduled patrol
  missions** + **alarm-triggered verification missions**; it does not hover 24h. Telemetry has
  `mission_id, phase (DOCKED/TAKEOFF/PATROL/HOVER/RTH/LANDING), lat/lon or x/y, alt_m, heading_deg,
  battery_pct, wind_mps, gps_ok, gimbal_pitch`.
- **Scripted day** (`data/scenarios/day1.jsonl`): ~6 patrols + 2 verification flights, 1 frame per 5 s while
  airborne. Each frame: `{frame_id, ts, mission_id, telemetry{...}, description: "…"}` plus a separate
  **ground-truth file** (`day1.truth.json`) with expected entities, events and alerts. Storylines must include:
  1. Blue Ford F150 enters ~08:15, leaves, re-enters ~17:40 → "entered twice today".
  2. Resident's white Tesla Model 3 (allowlisted) → logged, **no alert**.
  3. Person at main gate 00:01, dwelling > 5 min → **loitering CRITICAL** → agent dispatches verification
     flight → still present → escalate.
  4. Courier drops package at porch 14:10; unknown person removes it 15:30 → **LLM-only catch** (possible theft).
  5. Unknown grey sedan passes slowly 3× in an hour → casing pattern (LLM).
  6. Gate left open after 22:00 → safety/security alert.
  7. Smoke near garage → **EMERGENCY** safety alert.
  8. Telemetry: battery < 25% → RTH; wind > 10 m/s → abort; geofence breach; GPS loss.
  9. Night frame with poor visibility → low confidence → agent requests re-scan instead of guessing.
  10. Dog/deer in backyard at night → logged, alert **suppressed** (false-alarm handling).
  11. Scheduled pool maintenance (owner context "expected visitor 11:00–12:00") → person at pool **not** alerted.
- **Real video track**: 1–3 short royalty-free aerial clips (e.g. Pexels/Pixabay drone footage of a house,
  driveway, parking lot; check licence and record source URL in `data/videos/SOURCES.md`). Sample 1 fps with
  ffmpeg, describe with the VLM into the `Observation` schema, run the same pipeline, produce a one-sentence
  summary. Pair each clip with synthetic telemetry.
- **Precompute** heavy VLM work offline and commit the outputs (`data/processed/`). The deployed app replays
  them; only cheap/interactive LLM calls happen live.

## 3. Tech stack (defaults — propose changes in plan mode, don't silently switch)

- **Backend**: Python 3.11+, FastAPI, Pydantic v2, SQLite (FTS5 for keyword search, embeddings stored as
  BLOB + numpy cosine for semantic search — dataset is small; note LanceDB/pgvector/Milvus as the scale path).
- **LLM/VLM: Gemini only, different model tiers for different jobs.** Use the official `google-genai` Python
  SDK. All calls go through `backend/llm/` (one interface: `complete_json(prompt, schema)`,
  `describe_image(img, schema)`, `embed(texts)`, `chat_with_tools(...)`), so the provider could be swapped
  later. Use Gemini's native structured output (response schema) and native function calling.
  | Job | Primary | Fallback chain | When it runs |
  |---|---|---|---|
  | Frame perception (text → Observation JSON) | Gemini Flash | Flash-Lite → regex parser | Offline, precomputed |
  | Vision: real video frames → Observation, video summary | Gemini Flash | Flash-Lite | Offline, precomputed |
  | Embeddings for semantic search | Gemini embedding model | keyword FTS5 only | Offline + 1 call per query |
  | LLM reasoner (pattern alerts over memory) | Gemini Pro (strongest reasoning tier) | Flash | Offline, precomputed |
  | Analyst agent (follow-up Q&A, tool calling) | Gemini Flash (Pro if quota allows) | Flash-Lite → canned answers | Live |
  | NL → rule compiler | Gemini Flash | Flash-Lite → "try again later" | Live |
  Look up the **current** model IDs and **free-tier rate limits (RPM, RPD, TPM)** for each tier in the official
  Gemini docs before coding; don't hard-code from memory. Put them in env (`GEMINI_MODEL_PRO`,
  `GEMINI_MODEL_FAST`, `GEMINI_MODEL_LITE`, `GEMINI_MODEL_EMBED`).
  **Quota guard (critical on the free tier):**
  - Precompute all scenario and video perception and reasoning offline, with a client-side limiter that
    respects RPM (sleep and retry with backoff on 429). Commit the outputs.
  - Live calls are only agent Q&A, the rule compiler and query embeddings. Use a SQLite response cache keyed by
    normalised question, a per-IP limit (`RATE_LIMIT_PER_HOUR`), and a global daily budget
    (`LIVE_DAILY_CALL_CAP`) set safely under the free RPD.
  - On 429 or quota errors, step down the fallback chain, then serve cached or canned answers with a polite
    note. Never surface a raw error.
  - Log model, tokens, latency and cache hits per call; the Evaluation page shows it.
  - Batch frames where possible (e.g. 5–10 text frames per perception call) to cut request count; record
    the accuracy trade-off in EXPERIMENTS.md.
  **Report point, "right model for each job":** record a small comparison in EXPERIMENTS.md. Run the same 20
  frames through Flash vs Flash-Lite, and the reasoner on Pro vs Flash over the same day, using
  alert precision/recall vs ground truth plus latency.
  All prompts live in `prompts/*.md` with version numbers (we'll show v1 → v2 in the report).
- **Agent**: explicit, readable tool-calling loop (~150 lines) with a recorded trace (tool name, args, result
  summary, latency, tokens). Tools: `query_index(time_range, object_class, zone, entity_id)`,
  `semantic_search(text)`, `get_entity(id)`, `get_timeline(window)`, `get_summary(level, id)`,
  `list_alerts(filters)`, `dispatch_verification(zone)` (simulated). Answers must cite frame IDs.
  (LangGraph considered — document the choice in DECISIONS.md either way.)
- **Frontend**: Next.js (App Router) + TypeScript + Tailwind CSS, Recharts for charts, custom SVG site map,
  Server-Sent Events (or client-side timed replay) for the live replay.
- **Tests**: pytest (unit + scenario/integration), plus an **eval harness** that scores alerts against ground
  truth and writes `data/processed/eval_report.json` which the UI renders.
- **Deploy (free tier, decided)**:
  - Frontend: **Vercel Hobby** (Next.js), env `NEXT_PUBLIC_API_URL`.
  - Backend: **Hugging Face Spaces, Docker SDK, free CPU**. FastAPI on port 7860, with the SQLite DB and
    processed data baked into the image (read-only; any runtime writes go to /tmp). Secrets go in Space
    settings. Check the current Spaces sleep and hardware rules in the docs, and design for them.
  - Keep-warm: a GitHub Actions cron that pings `/api/health` on a schedule shorter than the sleep window.
  - **Static snapshot fallback**: the build copies precomputed JSON (alerts, logs, frames, entities, evals,
    summaries and ~15 canned agent Q&As) into `frontend/public/snapshot/`. If the API doesn't answer within
    ~4 s, pages use the snapshot and show an "offline snapshot" badge. Agent chat then offers the canned
    questions instead of failing. **The deployed link must never show a blank page or a raw error.**
  - Per-IP rate limit, response cache, CORS limited to the Vercel domain, and a polite message if the LLM
    quota is exhausted.
- Secrets only via env vars (`GEMINI_API_KEY` is the only key). Never commit keys. `.env.example` only.
  `.env` is in `.gitignore` from the first commit.

## 4. Schemas (keep stable; changes go in DECISIONS.md)

```python
Observation: frame_id, ts, mission_id, zone, source("scripted"|"vlm"), objects:[{label, attributes{color, make, model,
  clothing, plate, action}, bbox_hint?, confidence}], scene{lighting, weather, visibility}, raw_description
Entity: entity_id, kind(person|vehicle|animal|object), signature(attributes), first_seen, last_seen,
  sightings:[frame_id], zones_visited, known(bool, from allowlist), notes
Event: event_id, ts, type, entity_id, zone, frame_ids, details
Alert: alert_id, ts, severity(INFO|WARNING|CRITICAL|EMERGENCY), category(security|safety|flight), source(rule|llm),
  rule_id?, message ("Person loitering at main gate, 00:01."), evidence_frame_ids, confidence, recommendation,
  status(open|acked|dismissed|false_positive)
LogLine: ts, text ("Blue Ford F150 spotted at garage, 12:00."), entity_id, frame_id
```

## 5. Dashboard (what reviewers will click)

Pages / panels (left nav, keyboard friendly, every item deep-linkable):
1. **Mission Control (home)**: SVG site map with zones, drone path, entity pins; replay controls (play/pause,
   speed 1×–60×, scrub); live frame card (frame image for video track, or text description); telemetry strip;
   alert toasts as they fire; KPI row (frames processed, entities, events, alerts by severity).
2. **Alerts**: severity-sorted feed, rule vs LLM badge, evidence frames, recommendation, ack/dismiss.
3. **Activity log**: the human-readable log lines, filterable.
4. **Frame index explorer**: query by time range, object, zone, entity; free-text box that accepts
   "show all truck events"; results table with thumbnails/descriptions.
5. **Entities (memory)**: cards per tracked entity with timeline of sightings ("V-003 blue Ford F150 — 2 entries").
6. **Ask the agent**: chat with follow-up questions, cited frame links, expandable reasoning trace.
7. **Rules**: YAML rules list, NL→rule compiler with diff + approve, "backtest on history".
8. **Evaluation**: test results (pass/fail list from pytest JSON), alert precision/recall/F1, rules-only vs
   rules+LLM ablation, robustness tests (paraphrased/noisy descriptions), latency/cost per frame.
9. **How it works**: architecture diagram, scaling notes, links to report/video.
- Header shows the one-sentence video summary and a "Daily digest".
- Header: "RAKSHAK" wordmark in Geist Mono (our own; no FlytBase logo), a small status dot (green = live
  API, amber = offline snapshot), and the active provider and model shown on hover.
- Footer: "RAKSHAK, a prototype built by [Your Name] for the FlytBase Agentic AI Engineer assignment. Not an official FlytBase product."

## 6. Design system (match FlytBase's look, do NOT copy their logo/wordmark)

Taken from the live CSS of flytbase.com (primary) and lifeatflytbase.com (accents):
- **Theme**: dark product-console style like flytbase.com.
- Colours: `--bg #1A1A1A`, `--surface #242424`, `--surface-2 #2E2E2E`, `--border #3D3D3D`,
  `--text #F0F0F0`, `--text-2 #D6D6D6`, `--muted #999999`, `--muted-2 #8A8A8A`,
  `--brand #D95B28` (FlytBase orange: primary buttons, active nav, highlights), `--brand-tint rgba(217,91,40,.15)`,
  `--ok #10B981`, `--info #1193D4` (careers-site blue), `--warn #F2C202` (careers-site yellow),
  `--critical #EF4444` (our addition; alerts need a red).
- Fonts: **Geist Sans** (body/UI), **Geist Mono** (eyebrow labels, timestamps, IDs, numbers — UPPERCASE,
  letter-spacing ~0.12em, small orange square "■" before eyebrows), **Lora italic** for one accent word in big
  headings (flytbase.com does "from one site to *many*").
- Background: subtle dotted grid (1px dots, ~24px spacing, low opacity) as on both sites.
- Buttons: rectangular, small radius (2–4px), solid orange with uppercase mono label; secondary = ghost with
  1px `--border`. Cards: `--surface`, 1px `--border`, 6px radius, no heavy shadows.
- Careers-site nod (optional, tasteful): **Press Start 2P** pixel font only on the boot/loading screen
  ("RAKSHAK ONLINE") or empty states. Nowhere else.
- Accessibility: WCAG AA contrast, focus rings, never use colour alone for severity (icon + label too).
- Responsive down to tablet; desktop-first.

## 7. Working rules for Claude Code

- Start each phase in **plan mode**; show the plan; wait for my OK before writing code.
- Small, reviewable commits per step with clear messages.
- After each phase append to:
  - `docs/PROCESS_LOG.md` — what I asked, what you built, what was AI-generated vs my edits, problems hit.
  - `docs/DECISIONS.md` — decision, alternatives considered, why (ADR style, 5–10 lines each).
  - `docs/EXPERIMENTS.md` — any experiment (prompt v1 vs v2, sampling rates, rules vs LLM), with numbers.
- Never fabricate metrics. Every number in the UI/report comes from code that ran.
- Explain non-obvious code in plain English in the PR/commit description so I can explain it on video.
- Keep LLM calls deterministic where possible (temperature 0, JSON schema / structured output, retries with
  validation). Cache LLM results on disk keyed by prompt hash.
- If a choice materially affects cost, deployment or the demo's reliability, ask me first.
