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

## D12. A warehouse loading bay as the second real clip
- The brief is about property security; the first real clip (Oak Park street) shows houses but almost
  nothing happens in it. A security agent needs people and vehicles doing things.
- Considered: more residential stock footage (mostly empty streets), staged footage (not available).
- Chose a Pexels clip of a commercial loading bay (truck, forklift, people, passing traffic) and framed it as
  a second, commercial property with its own rules (data/video_rules.yaml). Same pipeline, different site.
- Trade-off: it is not a home. It shows the agent is not tied to one site type, which is FlytBase's market.

## D13. What Hugging Face is used for
- The brief suggests setting up Hugging Face Transformers among other tools. We run two HF models ourselves,
  offline on a laptop: facebook/detr-resnet-50 (boxes for the tracker and the video cascade) and
  openai/clip-vit-base-patch32 (text-to-frame search over the clip). No HF API calls, no HF hosting.
- Dropped: HF Spaces (Docker showed as paid, D11) and MiniLM sentence embeddings (too big for a Vercel
  function; Gemini embeddings instead). Gemini does all language work; HF does the cheap per-frame vision.

## D14. A simple box tracker instead of a tracking library
- Considered ByteTrack / DeepSORT. Both need extra dependencies and are hard to explain in a sentence.
- Chose IoU + centre-distance matching on DETR boxes, with camera-shift compensation (FFT phase
  correlation, since the drone moves) and a 4-frame minimum. 57 raw tracks became 26.
- The VLM then sees numbered boxes and says which tracks are the same thing. The tracker supplies
  "where and how long", the VLM "what it is". Ground speed and driver-inside-vehicle are measured, not asked.

## D15. Try it: stateless replay instead of a server-side session
- A "live" inject needs memory as it stood at a chosen time. Vercel functions keep no state between calls.
- Chose: each request replays the stored observations up to that time (rules only, ~0.1 s), then runs the
  visitor's frames on top. Nothing is written; visitors cannot affect each other or the stored day.

## D16. Re-ID v2: garment groups and typo tolerance, shipped after the held-out day
- day3's messy wording ("black cap" / "black hat", "green parka" / "green jacket", "navy swetr") split 7 people
  into 14 entities, which caused duplicate alerts and a false alert on the expected pool technician.
- Chose: small hand-written garment groups (caps, jackets, uniforms, hoodies, vests) and a 0.8 string-similarity
  match for typos. Considered: embedding similarity on clothing text (harder to explain, and a new model call
  for every comparison).
- Checked on all three days before turning it on: no change on day1 and day2, day3 persons 14 → 8 and
  duplicates 9 → 4. Because it was designed after seeing day3, the day3 cold run stays the headline number.

## D17. Experiments that skip the LLM cache
- The cache key is model + prompt, so rerunning the same prompt replays the same answer. That hides run-to-run
  variation. `LLM_SKIP_CACHE=reasoner,...` turns the cache off for the named jobs only; the variance
  experiment (E12) uses it so its three runs are three real calls.

## D18. v4: memory changes the decision (return, tampering, carried items, colour words)
- Found on the live Try page: the hooded person from the 00:03 police-recommended incident came back at 02:14 and
  got a fresh, generic WARNING. Their latch-trying was perceived (action: tampering) and then ignored. A carried
  crowbar was its own entity and never reached the alert. "Black hoodie" did not match "dark hoodie".
- Chose plain rules over more LLM calls: a RETURN_AFTER_ALERT event (unknown person, earlier WARNING-or-worse
  security alert, back after 10+ min away) and rule R12, which joins the earlier incident's thread at no lower
  severity; a TAMPERING event and CRITICAL rule R13 "Attempted entry"; high-risk items (crowbar, bolt cutters,
  ladder, weapon, jerry can, balaclava) attached to the person and named in the alert; colour synonyms in re-ID
  (dark = black, dark blue = navy, grey = gray, light = white).
- Folding moved into `backend/core/incidents.py` so the day pipeline and the Try page behave the same. For 30 min
  after a return, other security alerts on that person join the same incident instead of opening new ones.
- The reasoner's "return" trigger is removed: R12 now catches it without a model call. Considered keeping both
  (the LLM would only repeat the rule's alert).
- Side effect on day1: the latch frames at 00:02 now make "Attempted entry" the incident headline; the brief's
  "Person loitering at main gate, 00:03." is a step on the same thread.
- day3 was not unseen when v4 was built, so its first cold run stays the held-out number; the v4 run is a
  separate row ("after v4 fixes").
- The day1/day2 rerun and the day3 v4 run used gemini-3.5-flash-lite as the reasoner: all Flash models were out of
  daily quota (E1 had already shown Flash-Lite matching Flash on these days).
