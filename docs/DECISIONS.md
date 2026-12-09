# Decisions

Short ADR-style notes. Each one: what we chose, what else we looked at, and why.

## D1. Gemini only, with a model per job and a fallback chain
- **Chose:** one adapter (`backend/llm/gemini.py`) for every call, with a chain per job, a disk cache keyed by
  model + prompt hash, per-model pacing and a JSONL call log.
- **Considered:** calling the SDK directly from each module; adding a second provider.
- **Why:** free-tier limits are the main risk. One place to pace, retry, cache and log means a 503 or a
  daily quota on one model just steps down the chain, and every number on the Evaluation page comes from
  the same log.

## D2. No Gemini Pro; strongest Flash for reasoning
- **Chose:** `gemini-3.8-flash` (then 3.6 / 3.5 Flash) for the reasoner, digest and rule drafting;
  `gemini-3.1-flash-lite` (then 3.5 Flash-Lite) for perception, agent chat and the rule compiler.
- **Considered:** Pro, as the plan first said.
- **Why:** AI Studio shows Pro has no free quota on this key (429 with limit 0). Flash models allow
  20 requests a day each and Flash-Lite 500, so the many small jobs go to Flash-Lite and the few
  hard ones (about one call per patrol) go to Flash.

## D3. Small open models run locally instead of the HF Inference API
- **Chose:** MiniLM for semantic search, DETR and CLIP for the video cascade, all on CPU. (MiniLM was later
  replaced by Gemini embeddings; see D11.)
- **Considered:** Hugging Face Inference Providers for everything.
- **Why:** free accounts get no monthly inference credits, so the API route would fail mid-review. Local
  models have no quota, work inside the Space, and are small enough for a free CPU.

## D4. Event-sourced memory instead of "send frames to the LLM"
- **Chose:** frames become observations, observations update entities, entity changes become events, and
  alerts come from events. Every layer is stored and indexed.
- **Considered:** a sliding window of raw frames in an LLM prompt.
- **Why:** a day is ~1,800 frames. Memory lets the agent count ("entered twice") and explain exactly, and the
  reasoner prompt grows with the number of entities, not the number of frames.

## D5. Two brains: rules decide, the LLM only adds
- **Chose:** YAML rules for single-moment alerts; an LLM reasoner at the end of each patrol that can only
  add alerts, must cite frames that exist, needs confidence ≥ 0.5, and is de-duplicated against rule alerts.
- **Considered:** the LLM deciding all alerts; rules only.
- **Why:** rules are auditable and can't be talked out of a CRITICAL alert. Some threats are patterns over
  time (a parcel delivered then taken by a stranger, a car passing three times), which rules miss. The
  ablation on the Evaluation page shows what each brain adds.

## D6. Rule matching does not depend on perception wording alone
- **Chose:** re-identification by a points system on attributes (plate, colour, make, model, clothing,
  label, recency), and entry detection from the action plus context (first sighting moving at the gate).
- **Why:** LLM perception phrases the same thing differently ("F-150" vs "F150", "rolling through" vs
  "entering"). We found the second case through the dashboard: the F150 showed one entry instead of two.
  A regression test now covers it.

## D7. A plain tool-calling loop instead of LangGraph
- **Chose:** ~150 lines in `backend/agent/agent.py`: call the model, run the requested tools, feed results
  back, stop at 6 steps, then check citations against the index.
- **Considered:** LangGraph or an agent framework.
- **Why:** one loop is easy to explain on video and to trace in the UI. Nothing here needs a graph.

## D8. SQLite + FTS5 + numpy cosine for the index
- **Chose:** one SQLite file with tables per layer, FTS5 for keywords, embeddings as BLOBs with cosine in numpy.
- **Considered:** LanceDB, pgvector, Milvus.
- **Why:** a few thousand frames fit in memory, and SQLite ships inside the Docker image. The scaling path
  (Postgres + pgvector, object storage for frames, a queue between stages) is on the How it works page.

## D9. Precompute offline, replay online, keep a static snapshot
- **Chose:** perception, reasoning and video work run offline and are committed. The API serves them, and
  the frontend falls back to `public/snapshot` after 4 s. Live calls are only the agent and rule compiler,
  limited per IP and per day, and cached.
- **Why:** the reviewers' visit must never hit a sleeping Space, an exhausted quota or a raw error.

## D10. Client-side pages in Next.js 16
- **Chose:** client components that fetch from the API or the snapshot; components that read URL
  parameters sit under `<Suspense>`, as the Cache Components docs require.
- **Why:** the data is static per scenario and the fallback logic is simpler in one place in the browser.

## D11. Host the API on Vercel too, with Gemini embeddings
- **Context:** at deploy time Hugging Face showed Docker Spaces as paid on this account, and free CPU was
  greyed out, so the planned backend host was gone.
- **Chose:** a second free Vercel project runs the FastAPI app as a Python function (`app.py` at the repo
  root). The bundle has to stay small, so meaning search uses `gemini-embedding-001` (768-d) instead of
  MiniLM: the 228 distinct frame texts were embedded once into the index, and each search costs one call.
- **Considered:** a Gradio Space on ZeroGPU (unclear whether a custom API is allowed); paying for HF PRO.
- **Trade-offs:** no sleeping container and no keep-warm job, but the per-IP limit and daily cap are per
  function instance rather than global, and the LLM cache starts from the committed copy in `/tmp` on each
  cold start. If the embedding call fails, the search falls back to keywords.
