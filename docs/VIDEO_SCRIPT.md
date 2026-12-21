# RAKSHAK video script (about 4 min 30 s)

Record rakshak-agent.vercel.app at 1440 px wide. Open the site once before recording so the badge says LIVE.
Bold lines are what you say. Plain lines are what you click.

## 0:00 What it is (20 s) · Mission control
**"This is RAKSHAK. A drone sits in a dock and flies patrols over a home. Nobody has time to watch hours of
that footage. RAKSHAK watches it, remembers what it saw, raises alerts with a next step, and answers questions
with the exact frames as proof."**

## 0:20 How it works (40 s) · How it works page, then back to Mission control
**"Every frame goes through five steps. Perception turns the text or image into objects. Memory gives each
person and vehicle a stable ID, so it can count and recognise them. Events come from changes: entered, left,
came back. Then two brains raise alerts. Fixed rules handle single moments, like a person at the gate at
midnight. A Gemini reasoner reads the whole day and finds patterns that rules can't see. A model can add alerts,
but it can never cancel a rule."**
- Press space to play the day. Click the alert tick near 15:21.

## 1:00 An alert rules can't catch (35 s) · Alerts
- Open the package-theft alert.

**"A courier leaves a parcel at 14:09. At 15:21 a stranger walks off with it. No single frame looks wrong, so
no rule fires. The reasoner connects the two frames and alerts 70 seconds after the theft. When I ran the
reasoner only at the end of each patrol, the same alert took almost ten minutes. Calling it on events costs four
extra calls a day."**
- Point at the evidence frames and the recommendation.

## 1:35 Memory and the index (30 s) · Memory, then Frame index
**"Memory is what makes counting possible. The blue F150 has two entries today."**
- Frame index: type `show all truck events`.

**"The brief's own query. One SQLite file, searchable by time, object, zone or meaning."**

## 2:05 Ask the agent (30 s) · Ask the agent
- Ask "How many times did the blue F150 enter today?", then "Was the package collected by a resident?"
- Open the reasoning trace.

**"The agent is a plain tool-calling loop. Every frame it cites is checked against the index, and anything it
made up is removed before you see the answer."**

## 2:35 Analyse your own video, live (35 s) · Analyse your video
- Click the sample "Someone covers a camera · 23:30", then Analyse. Let the clip play.

**"Any video works here, including one you upload. It plays like the drone's live feed. My browser picks the
keyframes where the picture changes and sends them in small batches. Each batch is analysed with what the agent
already knows from the earlier ones, so the same person keeps the same ID. The alert pops up while the clip is
still playing: a person covering the camera, CRITICAL, with what to do, and how many seconds after the event it
was raised. Then I can ask 'should I worry?' about this video."**
- Optional: run "Dog walk at night" to show that ordinary activity stays quiet.

## 3:10 Real video (30 s) · Real video, warehouse clip
- Play the clip.

**"The same pipeline runs on real footage. A local DETR model finds the boxes, a tracker links them, and Gemini
names each box. A cheap filter decides which frames need the vision model at all. On the second clip, a street
fly-over, that cut vision calls by 54 percent."**
- Optional: switch to the "Oak Park fly-over" tab while you say the last line.

## 3:40 Honest evaluation (35 s) · Evaluation, Day 3 tab
**"I built against days one and two, so those scores are optimistic. For day three I wrote the answer key first
and ran the agent once, cold. It found five of seven alerts. The misses had one cause: messy wording split one
person into several. I fixed re-ID and memory, and it now finds six of seven, but that is no longer an unseen
result."**

## 4:15 Scale and close (15 s) · How it works, scale panel
**"Each site is its own stream, so it shards by site. Real video costs about two dollars a site a day on paid
Flash-Lite, and running the detector on the dock would cut that further. I'm Prabhav Khare. Thanks for
watching."**
