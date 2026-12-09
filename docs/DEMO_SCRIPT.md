# 5-minute video script

Record the deployed site at 1440 × 900, browser zoom 100%. Speak plainly; each section lists what to click and
what to say. Times are targets.

## 0:00–0:25 · What it is (Mission control, paused)
- Show the header: day switcher, one-sentence summary, status dot.
- Say: "RAKSHAK is a security analyst agent for a docked drone. It reads the drone's frames and telemetry,
  remembers who and what it has seen, raises alerts and answers questions about the day. This is one
  scripted day at a fictional house: ten patrols, about 1,800 frames."

## 0:25–1:20 · The day replayed (Mission control)
- Press Play at 30 fps. Let the midnight patrol run: the person at the gate, then the loitering alert toast.
- Point at the map: the drone, the dashed camera line, the zone lighting up, the pins.
- Say: "The camera's ground point comes from altitude, heading and gimbal pitch, which tells us which zone
  we're looking at. The loitering alert is a rule: same person at the gate for three minutes after hours.
  The rule's action sends the drone to hover there, and those verification frames go back through the same
  pipeline."
- Jump to incident: the package theft at 15:21.

## 1:20–2:10 · Two brains (Alerts)
- Open Alerts. Show the rule alert format: "Person loitering at main gate, 00:03."
- Open "Why?" on the package theft (LLM REASONER badge). Read one sentence of its reasoning, click an evidence frame.
- Scroll to "Not alerted, on purpose": the pool worker (expected visitor), Rahul (resident), the deer.
- Say: "Rules handle single moments and can't be overridden. Some threats are patterns over time, like a
  parcel delivered at 14:09 and taken by a stranger an hour later. At the end of each patrol a stronger
  Gemini model reads a compact memory of the day and can only add alerts, with real frame IDs as evidence."

## 2:10–2:50 · Memory and the index (Memory, Frame index)
- Memory: click V-003 Blue Ford F150. Two entries, the timeline of sightings.
- Frame index: run "show all truck events", then "between 15:00 and 16:00", then meaning search
  "someone taking a parcel".
- Say: "Objects are matched across frames by colour, make, model, clothing and plate, so the truck keeps one
  ID all day. Every frame is in SQLite with full-text search and MiniLM embeddings."

## 2:50–3:40 · Ask the agent (Ask the agent)
- Ask "How many times did the blue F150 enter today?", then the follow-up "Anything suspicious after 10pm?"
- Open the reasoning trace: tool calls, arguments, latency.
- Say: "It's a plain function-calling loop over nine tools. Answers must cite frames, and any frame ID that
  isn't in the index is removed before you see it."

## 3:40–4:10 · Plain-English rules (Rules)
- Compile "Alert me if anyone is near the pool after 10pm". Show the YAML diff and the backtest.
- Say: "The starting rule file was drafted by Gemini and reviewed by me; every edit is marked in the file.
  New rules go through the same schema, and are backtested on stored history before approval."

## 4:10–4:35 · Real video (Real video)
- Show the one-sentence summary and the cascade numbers (frames sent vs reused).
- Say: "The same pipeline on real drone footage. A cheap cascade of pixel change, DETR and CLIP decides which
  frames are worth a vision-model call."

## 4:35–5:00 · Proof and scale (Evaluation, How it works)
- Evaluation: recall/precision, the ablation table, the test list.
- Say: "Each day has a ground-truth file written before the agent ran. Rules alone miss the pattern
  alerts; the reasoner adds them. For scale, the reasoner sees entity timelines rather than frames, so the
  prompt grows with what is on site, not with hours of video." End on How it works.
