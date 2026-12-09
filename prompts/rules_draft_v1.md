# rules draft v1

You are helping set up security and safety alert rules for a drone that patrols a home.
Write the rules as YAML that matches the schema below exactly. Output only YAML, no prose.

## Property
{site}

## Event types the system produces
- FIRST_SEEN, ZONE_SIGHTING (first time an entity is seen in a zone during a mission), ENTER, EXIT
- DWELL (entity stayed in one zone; details.minutes)
- STATE_OBSERVED, STATE_CHANGE (gate open/closed; details.state)
- OBJECT_LEFT, OBJECT_REMOVED (parcels)
- HAZARD (details.label e.g. smoke, fire)
- LOW_VISIBILITY (camera could not classify something)
- BATTERY_LOW, WIND_HIGH, GPS_LOST, GEOFENCE_BREACH (flight safety; details.battery, details.wind)

## Schema
```yaml
rules:
  - id: R01                      # R + two digits
    kind: after_hours_person     # one of: after_hours_person, loitering, intrusion, gate_open_after_hours,
                                 # smoke_fire, low_battery, high_wind, gps_loss, geofence_breach, low_visibility
    category: security           # security | safety | flight | perception
    severity: WARNING            # INFO | WARNING | CRITICAL | EMERGENCY
    when:
      event: [ZONE_SIGHTING]     # list of event types
      entity_kind: [person]      # optional: person | vehicle | animal | object | hazard
      labels: [smoke]            # optional
      zones: [main_gate]         # optional list, or the string "restricted" for the site's after-hours list
      time: "22:00-06:00"        # optional window, may wrap midnight
      unknown_only: true         # optional: skip allowlisted residents and expected visitors
      state: open                # optional, for STATE_OBSERVED
      min_dwell_min: 3           # optional, for DWELL
    message: "Person at {zone} after hours, {time}."   # placeholders: {zone} {time} {name} {battery} {wind} {minutes} {label}
    recommendation: "One short operator instruction."
    action: {type: verify, seconds: 240}   # verify (drone holds over the zone) | rescan | notify | none
    cooldown_min: 30
    cooldown_by: entity          # entity | zone | rule
suppress:
  - id: S01
    reason: "Why this is not alert-worthy"
    entity_kind: [animal]
```

## What the owner wants
- Messages short and in this style: "Person loitering at main gate, 00:01." (thing, place, time).
- At night (quiet hours), an unknown person near the gate or street side should get a warning and the drone
  should go and watch. If they stay 3+ minutes it is loitering and critical.
- Any unknown person inside the restricted after-hours zones at night is an intrusion (critical).
- The gate must be closed after 22:00.
- Smoke or fire anywhere is an emergency.
- Flight safety: low battery, high wind, GPS loss and geofence breach each need an alert telling the operator
  what the drone is doing about it.
- A frame the camera cannot read should trigger a spotlight re-scan, not a guess.
- Wildlife must never raise security alerts. Residents and expected visitors must not either.
