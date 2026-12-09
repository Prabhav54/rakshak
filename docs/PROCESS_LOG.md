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
- The first daily digest said "gate tampering". The gate was only left open, so that was an overstatement.
  The rerun's digest is accurate. Digests are shown with their model name so a reader can judge them.

## 6. Dashboard, and a bug it exposed
- Next.js 16 with Cache Components: pages are client components reading the API with a snapshot fallback.
- The Memory page showed the blue F150 with **one** entry. The storyline (and the brief) needs two.
  The cause: Flash-Lite described the morning arrival as "moving" ("rolling through the open gate") rather
  than "entering", and the code treated a first sighting as "already parked inside". Now a first sighting
  moving at the main gate counts as an arrival, with a regression test. This was found by looking at the UI,
  not by the tests, which is why the scenario tests now also run on the LLM output.

## 7. Real video
- Wikimedia Commons residential drone clip (CC BY 3.0, see `data/videos/SOURCES.md`), 1 fps.
- Cascade: pixel difference → DETR object counts → CLIP image distance decides which frames need the VLM.

## 8. Deployment
- Backend: Docker Space on Hugging Face (free CPU), data and LLM cache baked in.
- Frontend: Vercel, with the snapshot bundled so the site works while the Space sleeps.
