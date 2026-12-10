# vlm frame v3 (numbered tracks, changes only)

These are frames, in order, from a drone camera watching one site: {site}.
Frame ids, in the same order as the images: {ids}

A tracker has drawn an orange box with a number (T1, T2, ...) around each thing it is following. The
same number in two frames is meant to be the same thing. What was said about the last described frame:
"{previous}"

For each frame return:
- `changes`: one sentence on what CHANGED since the previous frame (or since the text above, for the first
  frame) in the real world that matters for security or safety, e.g. "The forklift has lifted the green
  crate onto the truck bed." If nothing meaningful changed, write exactly "No change." Never repeat the
  previous description, never describe the whole scene again, and never talk about the boxes, numbers or
  the tracker here (a box getting a new number is not a change in the world).
- `tracks`: one entry for every numbered box in this frame:
  - `track_id`: the number on the box, e.g. "T6"
  - `real`: false if the box is not a person or vehicle at all (e.g. a rooftop unit, a sign); true otherwise
  - `kind`: person or vehicle; `label`: e.g. person, worker, car, flatbed truck, forklift, van
  - `color`, `clothing`: only what you can see
  - `action`: parked, moving, driving past, stopping, loading, carrying, walking, standing or working
  - `zone`: loading_bay, warehouse_interior, street, parking_lane, sidewalk or roof
  - `position`: where it is in the frame, e.g. "top right"
  - `same_as`: if this box is clearly the same thing as a DIFFERENT number seen earlier (the tracker lost
    it and gave it a new number), that earlier number; otherwise empty
- `visibility`: "poor" if blur or glare make it hard to tell what things are.
Do not invent details or makes and models you cannot read.
