# Video sources

| File | Source | Licence | Notes |
|---|---|---|---|
| raw/oak_park_480p.webm | [Wikimedia Commons: Drone video of residential neighborhood near Frank Lloyd Wright's home and studio in Oak Park, IL](https://commons.wikimedia.org/wiki/File:Drone_video_of_residential_neighborhood_near_Frank_Lloyd_Wright%27s_home_and_studio_in_Oak_Park_,_IL.webm) by JeffSq (YouTube @JeffSq) | CC BY 3.0 | 141 s, 4K original; we used Wikimedia's 480p transcode. Sampled at 1 fps. |

Why this clip: a real aerial view over a residential street with houses, parked cars, driveways and
occasional people, which matches the kind of scene a docked drone over a home would see. It is a
neighbourhood fly-over, not our fictional property, so the video track uses scene zones from the VLM
(street, driveway, yard) rather than the Maple Residence polygons.

| File | Source | Licence | Notes |
|---|---|---|---|
| raw/warehouse_bay.mp4 | [Pexels: Warehouse Loading with Forklift and Trucks](https://www.pexels.com/video/warehouse-loading-with-forklift-and-trucks-39966866/) by Michael Rocha Mendez | [Pexels License](https://www.pexels.com/license/) (free to use, attribution not required; we credit anyway) | 18.25 s, 1920x1080 at 59.94 fps. Sampled at 4 fps, re-encoded to 960 px for the web player. |

Why the second clip (added 2026-12-10, now the default): one fixed site with a job going on (a forklift
loading a crate onto a flatbed at a kerbside loading bay, parked cars, a worker), so the pipeline has real
entities, events and safety alerts to find instead of a fly-over. The raw file is not committed.

## Sample clips for "Analyse your video" (added 2026-12-22)

Short clips from Pexels (Pexels License: free to use, no attribution required; credited anyway), trimmed
to at most 20 s and re-encoded at 360p. They live in `frontend/public/samples/clips/` with a saved
analysis each (`scripts/build_clip_samples.py`).

| File | Pexels video | Why |
|---|---|---|
| fire_drone.mp4 | 11584957 "Drone footage of fire and smoke" (seconds 10-30) | aerial view, hazard |
| cctv_tape.mp4 | 6258198 "A man covering CCTV camera with a tape" | vandalism of a camera |
| fence_climb.mp4 | 6002535 "Man doing parkour on a parking lot" | climbing over a fence |
| car_door.mp4 | 8104041 "Man trying to break down a car lock" (first 20 s) | tampering |
| night_walk.mp4 | 9897055 "A person walking its dog at night" | should NOT alert |

Tried and left out: 8102787 (the gun is never in view), 28053124 (bike theft, nearly black frames).
