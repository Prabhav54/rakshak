# RAKSHAK video script (about 6 min 45 s)

Record rakshak-agent.vercel.app at 1440 px wide, in your own voice. Open the site once before recording so the
badge says LIVE, and run the camera sample once so the model is warm.

Lines in quotes are what you say. Lines starting with "Do:" are what you click. Words in **bold** are the key
phrases: say them clearly and slow down a little on them.

Speak at a normal pace. If a section runs long, cut the line marked (optional), not the bold words.

## Key phrases to land

- **remembers the whole day**: context across hours, not frame by frame
- **two brains**: fixed rules plus a Gemini reasoner
- **a model can add an alert, but never cancel one**: safety by design
- **every alert cites its evidence frames**
- **closed loop**: an alert sends the drone back to check
- **analysed live, while the video plays**
- **held-out day, answer key written first, run once, cold**
- **what failed, and what I changed**
- **shards by site**

---

## 0:00 Hook (25 s) · Mission control, day 1

Do: the page is open and the drone is flying on the site map.

"This is RAKSHAK. A drone sits in a dock and flies patrols over a home. Nobody has time to watch hours of
that video. RAKSHAK watches it, **remembers the whole day**, raises an alert with a clear next step, and
answers questions with **the exact frames as proof**."

## 0:25 How it works (45 s) · How it works page

Do: point along the diagram from left to right.

"Every frame goes through a few simple steps. Perception turns the frame into objects: a blue F150, a person
in a grey jacket. Memory gives each person and vehicle a stable ID, so it can count them and recognise them
later. Events come from changes: entered, left, stayed too long, came back.

Then **two brains** raise alerts. Fixed rules handle single moments, like a person at the gate at midnight.
A Gemini reasoner reads the whole day and finds patterns that rules can't see. And one rule I never break:
**a model can add an alert, but it can never cancel one**."

## 1:10 An alert that rules can't catch (40 s) · Mission control, then Alerts

Do: press space to play the day, click the alert tick near 15:21, then open the package-theft alert.

"A courier leaves a parcel at 14:09. At 15:21 a stranger walks off with it. No single frame looks wrong, so no
rule fires. The reasoner connects the two moments and raises a CRITICAL alert **70 seconds after the theft**.
Here are the **evidence frames** and the recommended action.

When I first ran the reasoner only at the end of each patrol, the same alert took almost **ten minutes**.
Calling it when something important happens costs only four extra calls a day."

## 1:50 Closed loop (20 s) · Alerts, the 00:02 main gate alert

Do: open "Attempted entry at main gate, 00:02".

"At midnight someone tries the main gate. RAKSHAK doesn't just send a message. It sends the drone back to
check. That **closed loop** confirms the person is still there, so the alert stays CRITICAL: call the police,
keep the drone on the person."

## 2:10 Memory and the index (25 s) · Memory, then Frame index

Do: open the blue F150 card. Then on Frame index type `show all truck events`.

"Because it **remembers the whole day**, it can count. The blue F150 entered **two times**, at 08:13 and
17:38. And this is the brief's own query, show all truck events. Everything is in one SQLite file, searchable
by time, object, zone or meaning."

## 2:35 Ask the agent, and a mistake I fixed (40 s) · Ask the agent

Do: ask "How many times did the blue F150 enter today?". Open the reasoning trace.

"The agent is a plain tool-calling loop. You can see every tool it called. **Every frame it cites is checked
against the index**, and anything it made up is removed before you see it.

While testing, I asked 'should I worry?' and once it said 'no cause for worry', while a CRITICAL alert was
open. That is the worst possible answer for a security product. So I fixed it in code, not in the prompt. Now
for a 'should I worry' question, the open alerts always come first."

## 3:15 Analyse your own video, live (60 s) · Analyse your video

Do: click the sample "Someone covers a camera · 23:30", then Analyse. Let it play.

"This is the part an evaluator can test with any clip. You upload a video, or pick a sample, and it plays like
the drone's live feed. It is **analysed live, while the video plays**.

My browser picks the frames where the picture changes and sends them in small batches. Each batch carries
what the agent learned from the earlier ones, so the same person keeps the same ID across the clip.

And here it is. The alert pops up while the video is still playing: a person covering the camera, CRITICAL,
with what to do, and how many seconds after the event it was raised. On the car door clip that was **4.6
seconds**."

Do: click "Dog walk at night", then Analyse.

"Just as important, normal life stays quiet. A dog walk at night on a public path raises nothing. Too many
false alarms and people stop listening."

## 4:15 Real drone video (25 s) · Real video, warehouse clip

Do: play the clip and let the alerts appear.

"The full pipeline also runs on real drone footage. A local detector finds the boxes, a tracker links them,
and Gemini names each one. A cheap filter decides which frames even need the vision model. On the street
fly-over that cut vision calls by **54 percent**."

## 4:40 What failed, and what I changed (45 s) · Evaluation, ablation table

Do: point at the rows of the ablation table.

"A big part of this project was **what failed, and what I changed**.

Rules alone found 9 of 11 alerts on day one. They missed the parcel theft and a car passing three times. The
reasoner found both.

I expected the bigger model to win. After I rewrote the prompt, the small Flash-Lite model matched Flash. So
the prompt mattered more than the model size, and Flash-Lite gives me 500 free calls a day instead of 20.

On real clips I found bugs my tests had missed. One person got two alerts for one incident, and the first
version only alerted after the clip ended. Each fix now has a test. There are 100 tests, all passing."

## 5:25 Honest evaluation (35 s) · Evaluation, Day 3 tab

Do: switch to the Day 3 tab.

"I built the system while looking at days one and two, so those scores are optimistic. Day three is the real
test. It's a **held-out day: I wrote the answer key first and ran the agent once, cold**. It found five of seven
alerts, with one false alarm.

The misses had one cause: messy wording like 'black cap' and 'black hat' split one person into two. I fixed
memory and it now finds six of seven. But I say clearly that this second number is no longer unseen."

## 6:00 How I used AI (25 s) · How it works, or stay on Evaluation

"I used Claude Code as my coding assistant and Gemini inside the product. I planned first, wrote my rules for
the AI, like never invent a metric, and reviewed every plan before code was written. Gemini drafted the first
alert rules; I changed the ones that were unsafe, like high wind, from notify to abort and return home."

## 6:25 Scale and close (20 s) · How it works, Scale panel

"Each site is its own stream and memory, so it **shards by site**. Real video costs about two dollars a site a
day on paid Flash-Lite, and an uploaded 20 second clip costs about one cent.

I'm Prabhav Khare. Thank you for watching."

---

## Before you record

- Run the camera sample once just before recording. If the live model is busy, the six samples fall back to a
  saved result, so the demo never breaks.
- Keep the browser at 100 percent zoom and close other tabs.
- If you go over 8 minutes, cut "Closed loop" first, then "Real drone video".
