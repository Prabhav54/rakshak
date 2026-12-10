# RAKSHAK demo script (about 4 minutes 30 seconds; the brief allows 5)

Record https://rakshak-lemon.vercel.app at 1440 px wide, browser zoom 100%. Open /api/health once first so
the header dot says LIVE API. Read numbers off the Evaluation page while recording; don't memorise them.

## 0:00 Problem (20 s) - Mission control
"A dock-based drone flies patrols over a property. Each flight produces frames and telemetry. RAKSHAK turns
that into a log, alerts with a recommendation, and a memory you can question."
- Point at the site map and the timeline (grey blocks are missions, ticks are alerts).

## 0:20 One day, replayed (40 s) - Mission control
- Press space to play; click the tick near 15:21.
- "Every frame goes through perception, memory gives each thing a stable ID, events come from changes, and
  two brains raise alerts: fixed rules, and an LLM reasoner over memory."
- Use "Jump to incident" to open the package theft.

## 1:00 Alerts and why (40 s) - Alerts
- Select the package-theft alert. "No single-frame rule sees this: a parcel delivered at 14:09, taken at 15:21
  by someone else. The reasoner caught it and cites the frames."
- Show the incident thread, the Why box (model, prompt version, trigger) and the evidence chips.
- Press j / k; mark one alert as a false positive to show the human in the loop.

## 1:40 Memory and the index (35 s) - Memory, then Frame index
- Memory: the blue Ford F150 with two entries; the 24-hour strip shows when.
- Frame index: type "show all truck events" (the brief's own query); it returns the indexed frames.

## 2:15 Ask the agent (30 s) - Ask the agent
- Ask "Was the parcel stolen today?", then "Who took it?". Open the trace: tool calls and cited frames.

## 2:45 Real video (35 s) - Real video, Warehouse clip
- "Same pipeline on real footage: a loading bay, framed as a second, commercial property."
- Play. Boxes come from a local Hugging Face DETR model and a simple tracker; Gemini reads the numbered boxes.
- Two alerts: forklift at the kerb, traffic passing during loading. "The forklift's driver is not flagged:
  we measure that the person is inside the forklift's box."

## 3:20 Try it (30 s) - Try it
- Click "Hoodie returns at night": "Memory is rebuilt up to 23:30 and my frames run through it live. It
  remembers this person from midnight, and the after-hours rule fires."
- Click a sample image, then "Inject as a frame".

## 3:50 Does it work (30 s) - Evaluation
- Day1 and day2 score high, but say they are in-distribution.
- Click "day3 · held out": "Truth committed before the first run; one cold run." Read precision and recall.
  "Its main failure: memory split one person into several when the wording changed. Experiment E10 measures
  a fix."
- Event-triggered vs patrol-end (E11): the theft alert came about 8 minutes sooner for about 40% more calls.

## 4:20 Scale and close (10 s) - How it works
- Move the sites slider: "The per-site numbers are measured; the slider only multiplies them."
- "Built by Prabhav Khare."
