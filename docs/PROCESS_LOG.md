# Process log

What was asked, what got built, what was AI-generated and what I changed, and what went wrong.
Built with Claude Code as the coding assistant; Gemini is the only model the product calls.

## 1. Checking the plan against real limits (9 Dec)
- The plan assumed Gemini Pro for reasoning. AI Studio showed Pro has a free quota of 0 on this key, Flash
  models 20 requests/day each and Flash-Lite 500/day. `gemini-2.5-pro` and `gemini-2.5-flash-lite` returned
  404. The model split was redone around these numbers (DECISIONS D2).
- I asked whether Hugging Face APIs could replace Gemini. Free HF accounts get no monthly inference credits,
  so instead three small HF models run locally (MiniLM, CLIP, DETR) and Gemini stays for language work (D3).
- The API key had been pasted into `.env.example`. It was moved to `.env` (gitignored) before the first commit.

## 2. Site, simulator and ground truth
- Fictional "Maple Residence" on a 120 × 90 m grid with 13 zones (`data/site.json`).
- `backend/sim` scripts two days of dock missions: ten patrols on day 1, seven on day 2, one frame every 5 s,
  telemetry from a simple flight model (battery drain, wind, GPS loss, drift past the geofence).
- Each day writes a truth file before the agent runs: the 11 alerts that should fire on day 1 and the 3 on
  day 2, plus a "must not alert" list (resident Tesla, pool worker in the expected window, deer at night).
- Bug found: drift frames showed the zone the drone *meant* to look at, not the one the camera pointed at
  (a Tesla appeared on the east fence). The generator now projects the drifted pose.
- Bug found: the gate phrases said "nobody around" while vehicles were in the same frame. Phrases fixed.

## 3. Core pipeline
- Perception: Gemini Flash-Lite in batches of 25 unique descriptions; a regex parser is the fallback.
- Bugs found while checking regex output against truth:
  - "woman walking to the car" was parsed as a car. The parser now takes the earliest noun.
  - The thief in a *grey* jacket merged with the resident Anita in a *red* jacket because both were
    "person in jacket". Clothing now has to agree on both colour and garment (regression test added).
- Rules engine bug: a relaxed match meant for logging suppressions could also mark vehicles as suppressed
  under person rules. Relaxed matching now only applies to suppression entries.
- Day 2's intruder alerted twice because "person in black" didn't link to "person in black hoodie".
  Added a small re-ID bonus for anything seen within the last 5 minutes.

## 4. AI-generated component: the alert rules
- `scripts/draft_rules.py` gave Gemini (`gemini-3.6-flash`, 59 s) the rule schema, the site zones and the
  owner context, and asked for a rule set. Output: `data/rules.draft.yaml`, kept unchanged.
- I reviewed it into `data/rules.yaml`. Every change carries a `review:` comment. Main edits:
  high wind changed from "notify" to abort and return; geofence message fixed; cooldowns set per entity
  instead of global; and one rule added by hand (R11, unknown person in the backyard or pool by day).
- The rule compiler on the Rules page is a second AI component: plain English → validated YAML → backtest.

## 5. LLM run, day 1
- 1,846 frames; 156 unique descriptions perceived by Flash-Lite. The reasoner ran once per patrol.
- `gemini-3.8-flash` took 50–155 s per reasoner call and often returned 503; the adapter fell back to
  `gemini-3.6-flash` when needed. All 11 expected alerts fired, including the two only the reasoner can
  catch (package theft, grey car casing the street).
- The digest mentions "gate tampering". I first took that for an overstatement, then checked the scenario:
  the hooded person is scripted as "trying the gate latch" and "rattling the main gate", so it is right.
  Digests are shown with their model name so a reader can judge them.
- After the day-2 fixes, a rerun of day 1 raised "New furniture detected in backyard, 21:35" (INFO).
  Flash-Lite had turned "Backyard clear, furniture in place." into an object. Fixed parts of the property
  (furniture, plants, fences…) are now dropped after perception, with a regression test.

## 6. Dashboard, and a bug it exposed
- Next.js 16 with Cache Components: pages are client components reading the API with a snapshot fallback.
- The Memory page showed the blue F150 with **one** entry. The storyline (and the brief) needs two.
  The cause: Flash-Lite described the morning arrival as "moving" ("rolling through the open gate") rather
  than "entering", and the code treated a first sighting as "already parked inside". Now a first sighting
  moving at the main gate counts as an arrival, with a regression test. This was found by looking at the UI,
  not by the tests, which is why the scenario tests now also run on the LLM output.

## 6b. Day 2 run, and two reasoner problems
- All three expected day-2 alerts fired (intrusion 02:02, low battery 13:12, gate open 23:00). The reasoner
  added two more, and both were wrong:
  - "Unknown person in black crouching in backyard, 02:09" was the same intruder rule A-001 had already
    caught. De-duplication only compared alerts of the same kind. Now any LLM alert about an entity that
    already has an alert within the hour is dropped as a follow-up (it shows in the reasoner trace as
    "duplicate of A-001").
  - "Unknown vehicle parked in garage, 09:38" was the blue F150. The truth file says it must not alert, but
    nothing in the owner context told the agent whose truck it was, so the reasoner was not unreasonable.
    The scenario was inconsistent. I added one owner note ("the F150 belongs to our handyman") instead of
    allowlisting it, so logs still name it "Blue Ford F150". The before/after is in EXPERIMENTS.md.
- The before-fix outputs are kept in `data/processed/experiments/` so these comparisons can be re-scored.
- By now `gemini-3.8-flash` had used its 20 requests for the day (429), and the chain moved to
  `gemini-3.6-flash` automatically, at ~15 s per call instead of 50–155 s.

## 7. Real video
- Wikimedia Commons residential drone clip (CC BY 3.0, see `data/videos/SOURCES.md`), 1 fps.
- Cascade: pixel difference → DETR object counts → CLIP image distance decides which frames need the VLM.

## 8. Deployment
- Plan was a Docker Space on Hugging Face. When creating it, Docker showed as a paid option on this account,
  so I asked to move the API to Vercel as well (D11).
- That meant dropping sentence-transformers (too big for a function), so meaning search now uses Gemini
  embeddings. First rebuild hit 429: the embedding free tier counts every text in a batch as one request
  (100 a minute), so batches of 100 are now sent a minute apart, and the index builds into a temp file so a
  failed run can't delete the old one.
- Checked after the switch: "someone taking a parcel" still returns the theft frames (day1-01010 first),
  "animal at night" the deer frames; 56 tests pass.
- Frontend: Vercel, root `frontend/`, with the snapshot bundled so the site still works if the API fails.

## 9. v2 upgrade (prompts A-F), 10 Dec
- Asked for: cut explanatory text, a real second clip with tracking, a held-out day, reasoner v3, a
  live "try it", cleaner evaluation. I chose Flash-Lite for the live agent, a slim footer, and to review the
  day3 truth myself before any run ("I draft, you review").
- Video: Pexels loading-bay clip, DETR + a simple tracker + VLM v3 over numbered boxes. A hand-written truth
  file (from a 1 fps contact sheet) found two wrong alerts: the forklift's own driver flagged as "person near
  machine", and passing cars labelled parked. Fixed by measuring (driver box 80% inside the forklift; ground
  speed after camera-shift correction). Clip score went from 1 of 2 right to 2 of 2, no false alerts.
- day3: 2,067 frames, new storylines (fence probing, tailgating, a returner after a warning) and messy
  phrasing rewritten by Flash-Lite. Truth committed (1952df4) before the agent ever ran on it.
- Perception: the first metric blamed the model for attributes the text never said; fixed the metric
  first, then prompt v2 (E9).
- UI: one-screen mission control with a timeline, two-pane alerts with incident threads, memory table with
  24 h strips, how-it-works diagram and scale panel, Ctrl+K palette, Try it page, charts on Evaluation.
- Bug found while smoke-testing: image analysis returned 500 on Vercel because it imported a module that
  needs Pillow, which the API does not install. Moved the schemas; fixed in 01c09cd.

## 10. Held-out day, re-ID fix and reruns (10 Dec, evening)
- day3 was run once, cold, before any change: 5 of 7, precision 83%. I wrote down the misses before fixing
  anything (E10). One cause explained most of it: clothing wording split people into several entities.
- Re-ID v2 (D16) was checked rules-only on all days first, then made the default.
- The Flash quota on the first key ran out during the reruns (429), and 3.8-flash was also overloaded (503).
  The user created a key in a new Google Cloud project; day2 was rerun on 3.6-flash (8 of 8 calls ok).
  A day3 rerun on 3.8 got only 2 of 12 calls through, so it was thrown away and the committed cold run restored;
  a second rerun on 3.6-flash (10 of 12 ok) was written to an experiments folder instead of over the day.
- The eval's Flash-Lite variant for day3 first scored from an empty cache (0 of 12 calls), which would have
  shown a wrong number. The eval now records how many of those calls succeeded, and I warmed it with a live run.
- Agent bug: answers were all fallbacks for a while. The tool results were sent with role "tool", which
  gemini-3.5-flash-lite rejects (400) and the chain fell to it while 3.1 was overloaded. Changed to "user".

## 11. v4: memory changes the decision (10 Dec, evening)
- Asked: a returning suspect got a generic warning on the Try page, latch-trying raised nothing, a carried crowbar
  did not reach the alert, and "black hoodie" did not match "dark hoodie". Fix all four, show the recommendation on
  Try cards, rerun the days, keep day3's first run as the held-out number.
- Built (D18, E13): two events and two rules (R12 return, R13 attempted entry), carried items on the person,
  colour synonyms, and `backend/core/incidents.py` so the pipeline and the Try page fold alerts the same way.
  The Try page links the stored day's alerts to replayed entities through their evidence frames, because entity
  numbering can differ between code versions.
- Flash-Lite left the crowbar out of its object list on one run, so the frame text is also checked for
  high-risk items when a person is in the frame.
- First version of the return message named its own incident ("A-001 ... after incident A-001"); reworded.
- All Flash models were out of daily quota (429) and 3.1-flash-lite returned 503, so the user chose to rerun on
  3.5-flash-lite. The digest was hard-wired to the Flash chain; it now follows the run's reasoner chain.
- Also: Alerts page "Do" label is now "Recommended", incidents show "started HH:MM"; Evaluation title; day 3
  tab says "unseen" again with a tooltip; agent answers no longer leave "-001]" after ids like day1-V02-001
  (the frontend id pattern did not allow a hyphen); How it works lists the shipped reasoner model and adds a
  real-video projection to the scale panel.

## Agent safety guard (2026-12-10, late)
- Asked: make sure the agent can never say "no cause for worry" while a serious alert is open (found on the live
  site; a later live answer was correct, but only by chance, since no code had changed).
- Built: `alert_guard` in `backend/agent/agent.py`. For "should I worry / anything I should know" questions it reads
  the open EMERGENCY, CRITICAL and WARNING alerts in the asked time window, passes them to the model before it
  answers, and afterwards removes reassuring sentences and puts the open alerts first if the answer skipped them.
  Also applied to cached answers in `/api/ask`. One prompt line added to `prompts/agent_v3.md`.
- Tests: `tests/test_agent_safety.py` (6 tests, no API key needed). Suite: 86 passed, 3 skipped.
  `eval_report.json` pytest section refreshed; nothing else in it was rerun.
