# Experiments

Every number here comes from `eval/run_eval.py` (`data/processed/eval_report.json`, shown on the
Evaluation page) or from the scripts named in each section. Truth files were written with the
simulator, before the agent ran, and were not changed after seeing results.

## E1. What each brain adds (ablation)

Scored against `data/scenarios/day*.truth.json`. A hit is the right alert kind within the expected window
(−60 s / +120 s). Numbers from `eval_report.json`, 2026-12-10 evening (reasoner v3, perception v2, re-ID v2).

| Day 1 (11 expected alerts) | Found | Missed | False + | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| Rules + strong-Flash reasoner (shipped) | 11 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Rules + Flash-Lite reasoner | 11 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Rules only (LLM perception) | 9 | 2 | 0 | 1.00 | 0.82 | 0.90 |
| No LLM at all (regex perception) | 9 | 2 | 0 | 1.00 | 0.82 | 0.90 |

| Day 3, held out (7 expected alerts) | Found | Missed | False + | Duplicates | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| Rules + strong-Flash reasoner (shipped, first cold run) | 5 | 2 | 1 | 9 | 0.83 | 0.71 | 0.77 |
| Rules + Flash-Lite reasoner (re-ID v2) | 5 | 2 | 0 | 4 | 1.00 | 0.71 | 0.83 |
| Rules only (LLM perception, re-ID v2) | 4 | 3 | 0 | 4 | 1.00 | 0.57 | 0.73 |
| No LLM at all (regex perception) | 3 | 4 | 1 | 3 | 0.75 | 0.43 | 0.55 |

Day 2 (3 expected alerts): every variant finds all 3 with no false positives.

What it shows:
- Rules catch every single-moment alert with LLM perception. They cannot see the patterns that unfold over
  time: on day 1 the parcel delivered and later taken by a stranger, and the car passing slowly again and
  again; on day 3 the tailgater.
- The regex fallback holds up on the clean phrasing of days 1 and 2 but loses the day 3 fence intrusion,
  because day 3 was written with messy wording on purpose.
- With reasoner v3 the reasoner finds both day-1 patterns inside the truth window (under v2 the casing alert
  came one pass early and scored as a miss plus a false positive).
- Neither reasoner finds the day-3 perimeter probing or the return after a warning (see E10).
- Severity agreement on day 1 is 0.7. All three differences are cases where the system rated an alert
  higher than my truth file did: GPS loss and geofence breach are CRITICAL in the reviewed rules
  (WARNING in the truth file), and the reasoner rated the package theft CRITICAL.

## E2. Does the reasoner need the strongest model?

Same day, same memory, same prompt; only the model changes.

| Reasoner model | Median latency per call (real calls) | Pattern alerts found (day 1) |
|---|---|---|
| gemini-3.8-flash | 80.0 s (n=11) | package theft, casing (early) |
| gemini-3.6-flash (fallback when 3.8 was overloaded or out of quota) | 19.9 s (n=15) | same |
| gemini-3.1-flash-lite | 1.2 s (n=12) | none |

Flash-Lite answers 17–67× faster and returns valid JSON, but under reasoner prompt v2 it found neither
pattern. **Update (reasoner v3):** with the v3 prompt (patterns spelled out as checks, E11), Flash-Lite finds
both day-1 patterns and scores the same as the strong model on days 1 and 2, and better on day 3 (E1). So the
prompt mattered more than the model size here. The run-to-run spread is in E12. The
reasoner runs once per patrol, offline, so its latency doesn't matter and the stronger model is worth it.
For live chat the opposite holds, so the agent uses Flash-Lite.

## E3. Vision prompt v1 (free text) vs v2 (structured checklist)

`scripts/exp_vlm_prompts.py`: 18 real frames from the Oak Park clip (6 where DETR sees people, 6 with
vehicles only, 6 with nothing), `gemini-3.1-flash-lite`, 6 images per call. There are no hand labels, so
DETR is the reference. This measures agreement, not accuracy.

| | v1 caption + regex parse | v2 structured |
|---|---|---|
| Person present, agrees with DETR | 0.67 | 0.83 |
| Vehicle present, agrees with DETR | 0.50 | 0.78 |
| Vehicle count, mean absolute difference | 1.11 | 1.00 |
| Vehicles with a colour | 1.00 | 1.00 |

v2 is shipped. Asking for a checklist per object made the model look for each person and vehicle instead of
writing a scene sentence, and it removed the step of parsing free text back into objects.

## E4. Video cascade: how many frames need the vision model

1 fps over 141 s of footage. A frame goes to the VLM if 8 s have passed since the last description, the DETR
counts changed with real pixel change (> 0.03), or the CLIP image distance is > 0.12.
Result: **65 of 141 frames sent, 53.9% of vision calls saved**, in 11 batched calls. Frames not sent reuse
the last description, and the Real video page shows which is which and why.

## E5. Perception: Flash-Lite vs the regex fallback

Per-frame truth objects from the simulator (day 1: 524 objects).

| Day 1 | Object found | Colour | Make | Clothing | Extra objects |
|---|---|---|---|---|---|
| Flash-Lite (batches of 25 unique descriptions) | 1.00 | 0.92 | 0.62 | 1.00 | 123 |
| Regex fallback | 1.00 | 0.93 | 0.76 | 0.94 | 74 |

The LLM is not better on these scripted sentences. They are short and regular, which is exactly what a regex
handles well. I haven't broken down its lower "make" score yet. "Extra objects" counts things the truth file doesn't list (the gate,
garage door, dock lid), which are harmless. The LLM is kept because real descriptions won't be this
regular. Batching 25 unique descriptions per call turned 1,846 frames into 7 calls for day 1.

## E6. Fixes found by looking at the output, measured before and after

| Problem | Before | After |
|---|---|---|
| F150 arrival described as "moving through the gate" was not counted as an entry | 1 entry (expected 2) | 2 |
| Reasoner re-alerted an intruder already caught by a rule; flagged the handyman's truck | day 2 precision 0.60 (2 false +) | 1.00 |
| "Furniture in place" became a tracked object, giving "new furniture" alert | 1 extra INFO alert | 0 |
| Agent fallback model rejected the first model's function-call history (HTTP 400) | 2 of 15 answers fell back to raw search | 0 of 15 |
| Agent wrote frame ids built from times ([day1-08:14]) that the citation check missed | 2 unchecked ids | caught and removed (tested) |
| Agent said "two vehicles entered" beside a list showing one | wrong count | totals alone: still wrong; a sentence written by code ("1 of the 3 listed entered…"): correct |
| Agent cited the F150's *last* sighting (22:23, parked) as evidence for its 17:38 entry | real id, wrong evidence | each entry/exit carries the frame of its ENTER/EXIT event; correct frame cited |

Outputs from before each fix are kept in `data/processed/experiments/`.

The last two rows share a lesson: Flash-Lite at temperature 0 reliably makes the same slip given the same
input, so retrying doesn't help. What fixed it was changing what the tools return, so that counting and
evidence-picking happen in code and the model only has to phrase them.

## E7. Model latency and free-tier behaviour

Median latency of real calls, cache hits excluded:

| Job | Model | Median | Calls |
|---|---|---|---|
| Perception (25 descriptions per call) | gemini-3.1-flash-lite | 4.4 s | 14 |
| Agent turn | gemini-3.1-flash-lite | 4.3 s | 71 |
| Rule compiler | gemini-3.1-flash-lite | 7.8 s | 4 |
| Vision, 6 frames per call | gemini-3.1-flash-lite | 7.5 s | 11 |
| Video summary | gemini-3.6-flash | 29.4 s | 1 |
| Rule drafting | gemini-3.6-flash | 59.5 s | 1 |

`gemini-3.8-flash` was often overloaded (503) and used its 20 requests for the day during the second run
(429). The fallback chain moved to `gemini-3.6-flash` without any change to the code. Without LLM calls, the
pipeline costs 0.08–0.15 ms per frame on a laptop CPU.

## E8. Warehouse clip: tracker, track-based cascade, vision prompt v3 (2026-12-10)

Clip: Pexels 39966866, 18.25 s, a forklift loads a crate onto a flatbed at a kerbside loading bay. Sampled at
4 fps (73 frames). DETR boxes, linked into tracks; VLM `gemini-3.1-flash-lite` (Flash quota was spent that
morning, so the fallback model did this run; recorded in meta.json). All numbers from `backend/video/scene.py`.

| What | Before | After |
|---|---|---|
| Tracks from 73 frames (plain IoU → camera-shift compensation + drop tracks < 1 s) | 57 | 26 |
| Entities (one per track group → VLM "same as" + one-per-frame labels + parked-car row) | 17 | 6 |
| Frames sent to the VLM (old cascade: counts + CLIP → new: a stable track starts/ends, or 4 s) | 37 | 29 |
| Distinct frame texts among the described frames (v2 whole scene → v3 "what changed") | 20.7% | 62.1% |
| VLM says a person is present when DETR does (v2 → v3) | 86.2% | 96.6% |

- v3 sees the numbered boxes, so part of its agreement with DETR is by construction; the honest gain is
  that it says what changed instead of repeating the scene (v2 described 29 frames with 6 distinct texts).
- The first v3 run spent its "changes" on the tracker ("T7 re-labelled"). One sentence in the prompt (a new
  box number is not a change in the world) fixed it.
- The VLM rejected 3 track groups as rooftop units (DETR called them cars/trucks).
- Parked cars: as the drone pans, each car is re-detected as new tracks (11 "white car" entities). We cannot
  tell which fragment is which car, so they are one entity, counted by the most seen at once (5): a lower
  bound, not a guess.
- Zone hysteresis: one-off "roof" answers had moved a person and a car onto the roof. A new zone now counts
  only after two readings in a row; the stray lines are gone and a real roof visit would still show.
- Checking against a hand-written truth file (`data/videos/video_bay.truth.json`, from the clip at 1 fps,
  written after the first run) found two mistakes in that run:
  1. "Person close to a working forklift" was the forklift's own driver: his box sat entirely inside the
     forklift's. Fix: a person box 80%+ inside a vehicle box in most frames is that vehicle's driver.
  2. Two cars do drive past (about 9-16 s and 13-18 s); the VLM called every car "parked", so the
     "traffic during loading" rule never fired and I had wrongly dropped it. Fix: measure each track's
     movement after removing the camera's (median px per frame): parked things 0.6-4.3, the two passing
     cars 9.7 and 11.0; 6 or more counts as moving, whatever the VLM says.

| Clip vs truth (2 expected alerts) | Precision | Recall | Entities (8 expected) |
|---|---|---|---|
| First run (VLM attributes only) | 0.5 | 0.5 | 6 (driver merged into the doorway worker, passing cars inside the parked row) |
| With measured motion + driver check | 1.0 | 1.0 | 9 (one parked white car still splits off the row) |

  Two alerts is a check, not a statistic, and the fixes were made after seeing this clip's mistakes.

## E9. Perception: fixing the metric first, then prompt v1 vs v2 (2026-12-10)

Day1 showed 123 "spurious" objects and make right only 62% of the time (the regex fallback beat the LLM on
make). Looking at the errors, most were the scorer, not the model:
- 111 of the 123 were fixtures the text does mention ("Main gate shut", "Garage door closed", "Dock lid
  open"); the truth file only lists fixtures while they are open. Now counted as "fixture state reports".
- Most make misses were frames saying "a blue pickup truck" with no make; the prompt says never guess, and
  the truth carried Ford on every frame. Attributes are now scored only where the frame text states them.
- The 12 remaining spurious objects are the box in a courier's hands, which the truth leaves out (truth gap).

What was left is one real error: given "F150" without "Ford", Flash-Lite filled model but not make.
Perception v2 adds one rule (a named model states its make). Same descriptions, same model
(gemini-3.1-flash-lite), corrected metric; day3 not used (held out).

| Day | Prompt | Make (stated) | Colour | Clothing | Spurious | Fixture reports |
|---|---|---|---|---|---|---|
| day1 | v1 | 81.6% | 98.2% | 100% | 12 | 111 |
| day1 | v2 | 82.7% | 98.2% | 100% | 12 | 91 |
| day2 | v1 | 70.3% | 100% | 100% | 8 | 63 |
| day2 | v2 | 87.2% | 100% | 100% | 8 | 51 |

- v2 also lists "pool cover" from "Pool area empty, cover off"; it is a stated fixture like the dock lid, so
  "pool cover" was added to the fixture list (before that, v2 showed 22 spurious on day1).
- Small gain on day1, clear gain on day2; v2 is now the default. The regex fallback still scores 100% on
  make because its keyword table maps F150 to Ford deterministically.
- Old-metric numbers stay in eval_report.json ("perception_old_metric") for comparison.

## E10. Day3, the held-out day: run once, cold (2026-12-10 13:32 IST)
Truth (7 alerts, 8 must-not cases) committed in 1952df4 before any run. One run, reasoner pinned to
gemini-3.8-flash (13 calls, none failed), perception Flash-Lite v2. Nothing was tuned on day3 before this.

| | Found | Missed | False + | Duplicates | Precision | Recall | F1 | Mean time to alert |
|---|---|---|---|---|---|---|---|---|
| day3, shipped agent | 5/7 | 2 | 1 | 9 | 83% | 71% | 0.77 | 67 s |

- Found: fence intrusion (rule), tailgating (LLM, 08:41, same minute), unknown person in the backyard, after-hours
  person and loitering at 23:03-23:06.
- Missed: perimeter probing. The reasoner did write "fence probed at north, east and south sides", but only at
  08:57, seven hours after it happened, so it scores as a miss plus a false positive.
- Missed: return after warning. The returner came back at 23:37 and was remembered as a new person.
- Two must-not cases alerted (the scorer files them under duplicates): the pool technician at 11:07 (expected
  visitor) and Rahul at 17:37.
- Day1 and day2 were in-distribution (the same phrasing that the prompts were written against); day3 is the
  honest number.

Root cause, one for all three problems: messy wording split one person into several entities. Clothing
matching required a shared word, so "black cap" / "black hat", "white cap" / "white hat", "blue outfit" /
"blue uniform", "green parka" / "green jacket" / "green coat" and the typo "navy swetr" became 14 persons for 7.

### Re-ID v2 (garment groups + typo tolerance), measured after seeing day3
Flag REID_V2=1, off in the shipped runs. Rules only (no reasoner calls), so only rule alerts are compared:

| Day | Re-ID | Persons (truth) | Rule alerts found | Duplicates |
|---|---|---|---|---|
| day1 | v1 / v2 | 7 / 7 | 9 of 11 / 9 of 11 | 0 / 0 |
| day2 | v1 / v2 | 3 / 3 | 3 of 3 / 3 of 3 | 0 / 0 |
| day3 | v1 / v2 | 14 / 8 (7) | 4 of 7 / 4 of 7 | 9 / 4 |

- No change on day1 and day2; day3 entities nearly right, the pool-tech false alert goes away.
- Rahul's first frame says only "Man w/ glasses watering plants"; nothing ties it to him, so it still alerts.
- Shipped as the default after this table (REID_V2=1).

### Day3 rerun with re-ID v2 (after the fix, so not held out)
Reasoner pinned to `gemini-3.6-flash` (3.8 was overloaded: 503, then out of daily quota). 10 of 12 calls
succeeded; 2 failed with 429. Output in `data/processed/experiments/day3_reid2/`.

| | Found | False + | Duplicates | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| First cold run (re-ID v1) | 5/7 | 1 | 9 | 83% | 71% | 0.77 |
| Rerun, re-ID v2 | 5/7 | 1 | 4 | 83% | 71% | 0.77 |

- Duplicates fall from 9 to 4 and the pool technician no longer alerts. The same two alerts are still missed:
  the fence probing is still reported hours late, and the returner at 23:37 is still a new person, because
  "the same person came back after a warning" needs the reasoner to connect two visits that re-ID keeps apart.
- The site keeps the cold run as the day3 result; both rows are on the Evaluation page.

## E11. When to call the reasoner: on events vs only at patrol end (B2, day1, 2026-12-10)
Same day, same model pinned (gemini-3.6-flash), reasoner v3, perception v2. "Event-triggered" (shipped) also
calls the reasoner mid-patrol when something worth a look happens (package left or removed, a repeat
passer, tailgate, a return); "patrol end" calls it once per patrol.

| | Reasoner calls | Prompt chars | Found | Precision | Recall | Theft alert after it happened | Casing |
|---|---|---|---|---|---|---|---|
| Event-triggered (shipped) | 14 (14 ok) | 85,834 | 11/11 | 100% | 100% | 70 s | 25 s after the window opened |
| Patrol end only | 10 (8 ok) | 74,828 | 10/11 | 91% | 91% | 585 s | 2 h late (17:51), scored as a miss |

- 4 extra calls (+40%) buy a theft alert ~8 minutes sooner. That is the trade the design makes.
- Caveat, stated plainly: 2 of the 10 patrol-end calls (P07 15:59, P10 22:23) failed with 429 (the model's
  daily quota ran out mid-run). P07 is the patrol where the casing pattern would normally be reviewed, so the
  casing row is not a fair comparison; the theft row is (its patrol's call succeeded).
- The shipped day1 now scores 11/11 with no false positives or duplicates (was 10/11, 1 false positive, under
  reasoner v2 and perception v1). Day1 is in-distribution; see E10 for the held-out day.

## Quota note (2026-12-10)
The first key's Flash quota ran out mid-afternoon, which broke the first day2 rerun (5 of 8 calls 429). With a
key from a new Google Cloud project, day2 was rerun on `gemini-3.6-flash` with reasoner v3: 8 of 8 calls ok,
3 of 3 alerts, no false positives. Day1 was rerun too: all 14 reasoner prompts were identical, so all came from
the cache and the result did not change. The live API on Vercel still uses the first key.

## E12. Run-to-run variance (B5, 2026-12-10)
`scripts/exp_variance.py`: the full pipeline 3 times per day, reasoner on Flash-Lite (`fast` chain) with its cache
switched off (`LLM_SKIP_CACHE`), so each run makes fresh reasoner calls. Perception stays cached, so this measures
the reasoner only. Output: `data/processed/experiments/variance.json`.

| Day | Run | Reasoner calls ok | Found | False + | Duplicates | Precision | Recall |
|---|---|---|---|---|---|---|---|
| day1 | 1 | 11 of 14 | 11/11 | 0 | 0 | 100% | 100% |
| day1 | 2 | 14 of 14 | 11/11 | 0 | 0 | 100% | 100% |
| day1 | 3 | 14 of 14 | 11/11 | 0 | 0 | 100% | 100% |
| day3 | 1 | 11 of 12 | 4/7 | 1 | 4 | 80% | 57% |
| day3 | 2 | 12 of 12 | 5/7 | 0 | 4 | 100% | 71% |
| day3 | 3 | 12 of 12 | 5/7 | 0 | 4 | 100% | 71% |

- Day1 is stable: the same 11 alerts in every run, even the run where 3 calls failed (503).
- Day3 moves by one alert: run 1 missed the tailgating alert and raised one false alert, with one reasoner call
  failed. The script did not save which alert was false, so I do not say more about it.
- Three runs is a small sample. It shows the size of the spread (about one alert on the hard day), not a rate.

## E13. v4: memory changes the decision (2026-12-10 evening)
Changes (D18): RETURN_AFTER_ALERT + rule R12, TAMPERING + rule R13, high-risk items attached to the person,
colour synonyms in re-ID, incident folding shared by the pipeline and the Try page. The reasoner's "return"
trigger was removed. Reasoner for all runs below: gemini-3.5-flash-lite (Flash models out of daily quota).

| Run | Found | False alerts | Duplicates | Precision | Recall | Reasoner calls ok |
|---|---|---|---|---|---|---|
| day1 shipped, v4 | 11/11 | 0 | 0 | 1.0 | 1.0 | 13/14 |
| day2 shipped, v4 | 3/3 | 0 | 0 | 1.0 | 1.0 | 8/8 (all cached from E1's Flash-Lite run; day2 has no latch or return frames) |
| day3 first cold run (held out, before v4) | 5/7 | 1 | 9 | 0.833 | 0.714 | 5/13 |
| day3 re-ID v2 rerun (3.6-flash) | 5/7 | 1 | 4 | 0.833 | 0.714 | 10/12 |
| day3 after v4 fixes | 6/7 | 0 | 2 | 1.0 | 0.857 | 11/11 |
| day3 rules only, v4 code | 5/7 | 0 | 2 | 1.0 | 0.714 | no reasoner |

- The return at 23:38 is now caught by R12 without a model call, and joins the 23:03 incident (CRITICAL).
- The intruder seen at the south fence at 01:34 now joins the 01:05 intrusion as a return instead of a second
  intrusion alert, which is most of the drop in duplicates.
- Still missed: perimeter probing (the reasoner did not raise it in time).
- day1: the latch frames at 00:02 raise "Attempted entry", which becomes the headline of incident A-001; the
  loitering step (00:03) is on its thread and still scores.
- Try page, day1 at 02:14, live Flash-Lite perception: "a person in a dark hoodie standing at the main gate"
  re-identifies P-001 and gives CRITICAL "Person in dark hoodie back at the main gate, 2 h 10 min after the
  police-recommended incident", joined to A-001; "trying the gate latch" gives CRITICAL "Attempted entry at main
  gate"; "black hoodie with a crowbar climbing over the fence" matches P-001 and gives "Intruder with a crowbar at
  north fence" with "possible forced entry" in the recommendation.
- day3 was not unseen when v4 was built. Its first cold run stays the held-out result.
