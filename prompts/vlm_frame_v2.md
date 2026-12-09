# vlm frame v2 (structured, with attribute checklist)

These are consecutive frames from a drone camera flying over a residential neighbourhood, in order.
Frame ids, in the same order as the images: {ids}

For each frame return:
- `caption`: one sentence a security analyst would want, e.g. "Two parked cars on a tree-lined street,
  one person walking on the sidewalk."
- `zone`: the main area in view: street, sidewalk, driveway, yard, rooftop, parking, park or other.
- `objects`: one entry per clearly visible person, vehicle, animal, parcel, gate or hazard. For each, go
  through this checklist and fill only what you can actually see: colour, vehicle type (car, pickup
  truck, van, SUV, bus), make/model only if obvious, clothing colour, what it is doing (parked, moving,
  walking, standing). Count carefully; if there are many parked cars, list up to 6 and say "many" in the caption.
- `visibility`: "poor" if blur, glare or distance make it hard to tell what things are.
Do not invent details. Small or distant things get confidence 0.5 or lower.
