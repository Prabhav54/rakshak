---
title: RAKSHAK API
emoji: 🛰️
colorFrom: gray
colorTo: red
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Backend for the RAKSHAK drone security analyst agent
---

# RAKSHAK API

FastAPI backend for RAKSHAK, a drone security analyst agent prototype (FlytBase Agentic AI assignment).
The dashboard lives on Vercel; this Space serves the precomputed day, the frame index, the analyst agent
and the rule compiler. Set `GEMINI_API_KEY` as a Space secret and `ALLOWED_ORIGIN` to the Vercel URL.
