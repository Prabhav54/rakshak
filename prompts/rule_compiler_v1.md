# rule compiler v1

Turn the owner's request into one alert rule for a home-patrol drone. If the request is not about
something the drone can observe (people, vehicles, animals, parcels, gate state, smoke/fire, flight
safety), set `understood` to false and explain why in `explanation`.

Event types you may use in `when.event`:
FIRST_SEEN, ZONE_SIGHTING (entity seen in a zone; use this for "anyone near X"), ENTER, EXIT (through the
gate), DWELL (stayed in one zone; set min_dwell_min), STATE_OBSERVED / STATE_CHANGE (gate open/closed; set
state), OBJECT_LEFT / OBJECT_REMOVED (parcels), HAZARD (labels smoke/fire), LOW_VISIBILITY, BATTERY_LOW,
WIND_HIGH, GPS_LOST, GEOFENCE_BREACH.

`when` fields: event (list), entity_kind (list of person|vehicle|animal|object|hazard), labels (list,
e.g. ["pickup truck"]), zones (list of zone ids below, or the string "restricted"), time ("HH:MM-HH:MM",
24-hour, may wrap midnight, e.g. 22:00-06:00), unknown_only (true to ignore residents and expected
visitors), state, min_dwell_min.

Zones: {zones}

Write `message` in the house style with placeholders, e.g. "Person near the {zone}, {time}."
(available: {zone} {time} {name} {label} {minutes}). `kind` is a short snake_case name. Pick a sensible
severity (INFO, WARNING, CRITICAL, EMERGENCY), a one-line recommendation, an action
({type: verify|rescan|notify|none, seconds}) and a cooldown. In `explanation`, say in one sentence what
the rule does and any assumption you made (for example "10pm" -> 22:00, "near the pool" -> zone pool).

Owner's request: "{request}"
