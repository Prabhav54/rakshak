"""The two scripted days. Every storyline from CLAUDE.md section 2 lives in day1.

Phrases deliberately vary ("F-150", "pickup", "blue truck") so perception and re-identification
have to do real work instead of matching one fixed string.
"""
from backend.sim.world import Actor, World, seg

F150 = dict(
    id="f150", kind="vehicle", label="pickup truck",
    attributes={"color": "blue", "make": "Ford", "model": "F150"},
    phrases={
        "enter": ["blue Ford F-150 pickup driving in through the main gate", "a blue pickup truck entering at the gate",
                  "blue F150 rolling through the open gate"],
        "drive": ["blue Ford F150 moving up the driveway", "a blue pickup truck on the driveway"],
        "park": ["blue Ford F-150 parked by the garage", "a blue F150 pickup parked in front of the garage",
                 "blue truck parked at the garage"],
        "exit": ["blue Ford F150 pickup leaving through the main gate", "the blue pickup truck driving out of the gate"],
    },
)

TESLA = dict(
    id="tesla", kind="vehicle", label="car",
    attributes={"color": "white", "make": "Tesla", "model": "Model 3", "plate": "MH12 RK 4471"},
    phrases={
        "park": ["white Tesla Model 3 parked on the driveway, plate MH12 RK 4471", "the white Tesla sedan parked on the driveway"],
        "drive": ["white Tesla Model 3 reversing down the driveway", "white Tesla pulling onto the driveway"],
        "exit": ["white Tesla Model 3 leaving through the main gate", "white Tesla sedan driving out of the gate"],
        "enter": ["white Tesla Model 3 coming in through the main gate, plate MH12 RK 4471", "the white Tesla driving in at the gate"],
    },
)

ANITA = dict(
    id="anita", kind="person", label="person",
    attributes={"clothing": "red jacket", "gender": "woman"},
    phrases={
        "walk": ["a woman in a red jacket walking to the car", "woman in red jacket crossing the driveway"],
        "pickup": ["woman in a red jacket picking up the box from the front door", "a woman in red jacket carrying the parcel inside"],
    },
)

RAHUL = dict(
    id="rahul", kind="person", label="person",
    attributes={"clothing": "navy sweater", "gender": "man"},
    phrases={"garden": ["a man with glasses in a navy sweater watering plants", "man in navy sweater tending the garden beds"]},
)


def actor(spec: dict, *segments) -> Actor:
    return Actor(**spec, segments=list(segments))


def day1() -> dict:
    actors = [
        # 1. Blue F150 enters twice: morning and evening.
        actor(F150,
              seg("08:13", "08:17", "main_gate", "enter"), seg("08:17", "08:21", "driveway", "drive"),
              seg("08:21", "12:04", "garage", "park"), seg("12:04", "12:09", "main_gate", "exit"),
              seg("17:37", "17:41", "main_gate", "enter"), seg("17:41", "17:44", "driveway", "drive"),
              seg("17:44", "23:59", "garage", "park")),
        # 2. Resident Tesla (allowlisted): parked overnight, leaves in the morning, back in the evening.
        actor(TESLA,
              seg("00:00", "08:17", "driveway", "park"), seg("08:17", "08:20", "driveway", "drive"),
              seg("08:20", "08:24", "main_gate", "exit"),
              seg("17:44", "17:48", "main_gate", "enter"), seg("17:48", "23:59", "driveway", "park")),
        actor(ANITA, seg("08:14", "08:18", "driveway", "walk")),
        actor(RAHUL, seg("17:36", "17:52", "backyard", "garden")),
        # 3. Person loitering at the main gate just after midnight.
        Actor("loiterer", "person", "person", {"clothing": "dark hoodie"},
              {"stand": ["a person in a dark hoodie standing at the main gate", "someone in a dark hoodie lingering by the gate",
                         "person in dark hoodie at the gate, looking at the house"],
               "latch": ["the person in the dark hoodie is trying the gate latch", "hooded person rattling the main gate"]},
              [seg("00:00", "00:02:30", "main_gate", "stand"), seg("00:02:30", "00:09", "main_gate", "latch")]),
        # 4. Package delivered, then taken by an unknown person (only the reasoner should catch this).
        Actor("courier", "person", "person", {"clothing": "yellow vest", "role": "courier"},
              {"drop": ["a courier in a yellow vest leaving a box at the front door", "delivery person in yellow vest dropping off a parcel"],
               "walk": ["courier in yellow vest walking back to the gate", "a person in a yellow vest leaving through the gate"]},
              [seg("14:07", "14:11", "front_porch", "drop"), seg("14:11", "14:14", "main_gate", "walk")]),
        Actor("van", "vehicle", "van", {"color": "white"},
              {"park": ["white delivery van stopped on the street outside the gate", "a white van parked at the kerb"]},
              [seg("14:06", "14:15", "street", "park")]),
        Actor("package", "object", "package", {"color": "brown"},
              {"left": ["a brown cardboard box sitting by the front door", "parcel left on the porch", "brown box on the doormat"]},
              [seg("14:11", "15:22", "front_porch", "left")]),
        Actor("thief", "person", "person", {"clothing": "grey jacket"},
              {"walk": ["a person in a grey jacket walking in through the side gate", "someone in a grey jacket heading up the path"],
               "take": ["a person in a grey jacket picking up the box from the front door", "someone in a grey jacket walking off with the parcel"],
               "leave": ["person in grey jacket hurrying out of the gate carrying a box", "someone in a grey jacket leaving with a parcel"]},
              [seg("15:17", "15:20", "main_gate", "walk"), seg("15:20", "15:23", "front_porch", "take"),
               seg("15:23", "15:26", "main_gate", "leave")]),
        # 5. Grey sedan passes slowly three times in under an hour (casing pattern, reasoner only).
        Actor("sedan", "vehicle", "car", {"color": "grey"},
              {"slow": ["grey sedan driving slowly past the property", "a grey car crawling past the gate",
                        "grey sedan slowing down outside the house"]},
              [seg("15:04", "15:08", "street", "slow"), seg("15:23", "15:28", "street", "slow"),
               seg("15:48", "15:53", "street", "slow")]),
        # 6. Gate left open in the evening and still open after 22:00.
        Actor("gate", "object", "gate", {},
              {"open": ["the main gate is standing wide open", "main gate left open", "the gate is open"]},
              [seg("08:12", "08:25", "main_gate", "open"), seg("12:03", "12:10", "main_gate", "open"),
               seg("17:36", "17:49", "main_gate", "open"), seg("21:50", "23:59", "main_gate", "open")]),
        # 7. Smoke near the garage late at night.
        Actor("smoke", "hazard", "smoke", {"color": "grey"},
              {"rise": ["grey smoke rising from the garage roof vent", "thin smoke drifting out of the garage"]},
              [seg("22:17", "23:59", "garage", "rise")]),
        # 9 + 10. Something unclear at the north fence at night; with a spotlight it is a deer.
        Actor("deer", "animal", "deer", {"color": "brown"},
              {"blur": ["a shape that might be a person or an animal near the fence, can't tell"],
               "walk": ["a deer stepping over the low part of the north fence", "a brown deer by the north fence"],
               "graze": ["a deer grazing in the backyard", "brown deer wandering across the backyard"]},
              [seg("21:37", "21:42", "perimeter_fence_north", "blur", clear_action="walk"),
               seg("21:42", "21:50", "backyard", "graze")]),
        # 11. Expected visitor: pool maintenance between 11:00 and 12:00.
        Actor("pool_tech", "person", "person", {"clothing": "blue uniform", "role": "pool maintenance"},
              {"work": ["a worker in a blue uniform skimming the pool with a net", "person in blue uniform cleaning the pool"]},
              [seg("11:02", "11:50", "pool", "work")]),
        # Noise: ordinary street traffic and debris that should not raise anything.
        Actor("hatchback", "vehicle", "car", {"color": "red"},
              {"pass": ["a red hatchback passing on the street", "red car driving by"]},
              [seg("08:10", "08:13", "street", "pass")]),
        Actor("cyclist", "person", "cyclist", {"clothing": "green helmet"},
              {"pass": ["a cyclist in a green helmet riding past on the street"]},
              [seg("17:35", "17:39", "street", "pass")]),
        Actor("bag", "object", "plastic bag", {"color": "white"},
              {"blow": ["a white plastic bag blowing across the lawn", "something white tumbling over the lawn, looks like a bag"]},
              [seg("11:04", "11:09", "front_lawn", "blow")]),
    ]
    missions = [
        dict(id="P01", start="00:00", end="00:07"),
        dict(id="P02", start="08:10", end="08:26"),
        dict(id="P03", start="11:00", end="11:15"),
        dict(id="P04", start="11:58", end="12:12"),
        dict(id="P05", start="14:05", end="14:16"),
        dict(id="P06", start="15:00", end="15:40", battery=72),  # short recharge after P05, so it runs low
        dict(id="P07", start="15:45", end="16:00", gps_loss=[("15:53:00", "15:53:20")]),
        dict(id="P08", start="17:35", end="17:52"),
        dict(id="P09", start="21:30", end="21:46", drift=[("21:38:00", "21:38:15")]),
        dict(id="P10", start="22:10", end="22:26", wind_ramp=("22:20", "22:24", 11.5)),
    ]
    truth_alerts = [
        dict(kind="after_hours_person", zone="main_gate", severity="WARNING", window=("00:00", "00:02"), via="rule"),
        dict(kind="loitering", zone="main_gate", severity="CRITICAL", window=("00:02", "00:07"), via="rule"),
        dict(kind="package_theft", zone="front_porch", severity="WARNING", window=("15:20", "15:45"), via="llm"),
        dict(kind="low_battery", zone=None, severity="WARNING", window=("15:27", "15:34"), via="rule"),
        dict(kind="casing", zone="street", severity="WARNING", window=("15:48", "16:05"), via="llm"),
        dict(kind="gps_loss", zone=None, severity="WARNING", window=("15:53", "15:55"), via="rule"),
        dict(kind="geofence_breach", zone=None, severity="WARNING", window=("21:38", "21:40"), via="rule"),
        dict(kind="low_visibility", zone="perimeter_fence_north", severity="INFO", window=("21:37", "21:43"), via="rule"),
        dict(kind="gate_open_after_hours", zone="main_gate", severity="WARNING", window=("22:10", "22:16"), via="rule"),
        dict(kind="smoke_fire", zone="garage", severity="EMERGENCY", window=("22:17", "22:24"), via="rule"),
        dict(kind="high_wind", zone=None, severity="WARNING", window=("22:20", "22:26"), via="rule"),
    ]
    must_not_alert = [
        "Resident white Tesla Model 3 (allowlisted)", "Blue F150 entries are logged, not alerted",
        "Pool maintenance worker 11:00-12:00 (expected visitor)", "Deer in the backyard at night (wildlife)",
        "Resident Rahul in the backyard", "Courier delivery at 14:10", "Plastic bag on the lawn", "Passing street traffic",
    ]
    facts = {
        "f150_entries": 2,
        "loiterer_first_seen": "00:00",
        "package_delivered": "14:10",
        "package_taken_by": "unknown person in a grey jacket",
        "sedan_passes": 3,
    }
    return dict(name="day1", date="2026-12-08", seed=11, world=World(actors, fog=[("21:37", "21:42", "perimeter_fence_north")]),
                missions=missions, truth_alerts=truth_alerts, must_not_alert=must_not_alert, facts=facts)


def day2() -> dict:
    actors = [
        Actor("intruder", "person", "person", {"clothing": "black clothes"},
              {"climb": ["a person in black clothes climbing over the west fence", "someone dressed in black on top of the west fence"],
               "crouch": ["a person in black crouching near the back door", "figure in black clothes moving along the backyard"]},
              [seg("02:02", "02:06", "perimeter_fence_west", "climb"), seg("02:06", "02:14", "backyard", "crouch")]),
        actor(TESLA, seg("00:00", "07:54", "driveway", "park"), seg("07:54", "07:57", "driveway", "drive"),
              seg("07:57", "08:01", "main_gate", "exit")),
        actor(ANITA, seg("07:51", "07:55", "driveway", "walk"), seg("13:43", "13:48", "front_porch", "pickup")),
        actor(F150, seg("09:29", "09:33", "main_gate", "enter"), seg("09:33", "09:37", "driveway", "drive"),
              seg("09:37", "23:59", "garage", "park")),
        Actor("courier", "person", "person", {"clothing": "yellow vest", "role": "courier"},
              {"drop": ["a courier in a yellow vest leaving a box at the front door"]},
              [seg("13:03", "13:07", "front_porch", "drop")]),
        Actor("package", "object", "package", {"color": "brown"},
              {"left": ["a brown cardboard box sitting by the front door", "parcel on the porch"]},
              [seg("13:07", "13:45", "front_porch", "left")]),
        Actor("fox", "animal", "fox", {"color": "red"},
              {"walk": ["a fox trotting across the backyard", "small red fox sniffing around the backyard"]},
              [seg("19:32", "19:40", "backyard", "walk")]),
        Actor("sedan", "vehicle", "car", {"color": "grey"},
              {"pass": ["a grey sedan driving past on the street"]},
              [seg("19:35", "19:39", "street", "pass")]),
        Actor("gate", "object", "gate", {},
              {"open": ["the main gate is open", "main gate left open"]},
              [seg("07:56", "08:03", "main_gate", "open"), seg("09:28", "09:35", "main_gate", "open"),
               seg("22:40", "23:59", "main_gate", "open")]),
    ]
    missions = [
        dict(id="P01", start="02:00", end="02:12"),
        dict(id="P02", start="07:50", end="08:05"),
        dict(id="P03", start="09:25", end="09:40"),
        dict(id="P04", start="13:00", end="13:15", battery=45),
        dict(id="P05", start="13:40", end="13:55"),
        dict(id="P06", start="19:30", end="19:45"),
        dict(id="P07", start="23:00", end="23:12"),
    ]
    truth_alerts = [
        dict(kind="intrusion", zone="perimeter_fence_west", severity="CRITICAL", window=("02:02", "02:10"), via="rule"),
        dict(kind="low_battery", zone=None, severity="WARNING", window=("13:08", "13:14"), via="rule"),
        dict(kind="gate_open_after_hours", zone="main_gate", severity="WARNING", window=("23:00", "23:05"), via="rule"),
    ]
    must_not_alert = [
        "Resident Anita collecting the package (not theft)", "Fox in the backyard (wildlife)",
        "Single grey sedan pass (not casing)", "Blue F150 single entry",
    ]
    facts = {"f150_entries": 1, "package_taken_by": "resident Anita (red jacket)"}
    return dict(name="day2", date="2026-12-09", seed=22, world=World(actors), missions=missions,
                truth_alerts=truth_alerts, must_not_alert=must_not_alert, facts=facts)


SCENARIOS = {"day1": day1, "day2": day2}


def load(name: str) -> dict:
    return SCENARIOS[name]()
