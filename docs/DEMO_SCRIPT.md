# RAKSHAK demo script (about 4 minutes 30 seconds; the brief allows 5)

Record https://rakshak-agent.vercel.app at 1440 px wide, browser zoom 100%. Open /api/health once first so
the header badge says LIVE. Read numbers off the Evaluation page while recording; don't memorise them.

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
- On Day 1, click "Hoodie returns at night · 02:14": "Memory is rebuilt up to 02:14 and my two frames run
  through it live. It recognises the person from the midnight incident, where police were already advised, so
  this is not a fresh 'unknown person': it joins incident A-001 as CRITICAL. The second frame, trying the gate
  latch, raises Attempted entry."
- Optional: "Crowbar at the fence · 02:14": the crowbar is named in the alert and adds "possible forced entry".
- Click a sample image, then "Inject as a frame".

## 3:50 Evaluation (30 s) - Evaluation
- Day1 and day2 score high, but say they are in-distribution.
- Click "Day 3": "Unseen while building; truth committed before the first run; one cold run." Read precision
  and recall from the shipped row. "Its failures: memory split one person into several when the wording changed,
  and a returning suspect was treated as new. The rows below are later reruns with the fixes, so they are not
  held-out numbers: after v4 it finds 6 of 7 with no false alerts."
- Event-triggered vs patrol-end (E11): the theft alert came about 8 minutes sooner for about 40% more calls.

## 4:20 Scale and close (10 s) - How it works
- Move the sites slider: "The per-site numbers are measured; the slider only multiplies them. The second row
  uses the real clip: real video does not repeat, so vision calls are the cost that grows, and the cascade cuts it."
- "Built by Prabhav Khare."
