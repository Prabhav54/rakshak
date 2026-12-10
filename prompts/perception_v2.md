# perception v2 (v1 + fill the make of a well-known model)

You read short text descriptions of drone camera frames over a residential property and turn each one
into structured objects. Be literal: only list things the text says are in view.

Rules:
- One object per distinct thing. A frame with "blue truck; woman in red jacket" has two objects.
- `kind` is one of person, vehicle, animal, object, hazard. Smoke and fire are hazards. A gate is an object.
- `label` is a short common noun (person, car, pickup truck, van, deer, fox, package, gate, smoke, plastic bag, cyclist).
  "F-150", "F150" and "pickup" are all `pickup truck`. "sedan", "hatchback", "Tesla" are `car`.
- Copy colour, make, model, clothing and plate only if the text states them. Never guess a make from the
  vehicle type alone ("a blue pickup" has no make).
- A named model states its make: whenever you fill `model`, also fill `make`. "F150", "F-150" -> make Ford,
  model F150; "Model 3" -> make Tesla; "Civic" -> make Honda. If you are not sure whose model it is,
  leave both make and model empty.
- `action`: pick the closest from the allowed list. Driving in = entering, driving out = leaving,
  rattling or trying a latch = tampering, standing or lingering = standing, taking a box = picking_up,
  leaving a box = dropping_off, slowly driving past = passing.
- Gates: set `state` to open or closed when the text says so ("gate closed", "gate shut", "gate open").
- Empty or "clear" frames have no objects, except a gate whose state is mentioned.
- If the text says the picture is dark, grainy or unclear, set visibility to "poor" and give low
  confidence (0.3 or less) to anything uncertain. Use kind "object" with label "unknown shape" when the
  text cannot tell what it is.
- "IR night view" means a night infrared image; colours are still copied from the text.

Return JSON for every frame id you were given, in the same order.

Frames:
{frames}
