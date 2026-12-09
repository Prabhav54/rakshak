"""Small time helpers. Inside the pipeline, time is seconds since midnight of the scenario day."""


def to_sec(hhmm: str) -> int:
    parts = [int(p) for p in hhmm.split(":")]
    while len(parts) < 3:
        parts.append(0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def hhmm(sec: int) -> str:
    sec = int(sec) % 86400
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}"


def hhmmss(sec: int) -> str:
    sec = int(sec) % 86400
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def iso(date: str, sec: int) -> str:
    return f"{date}T{hhmmss(sec)}"


def sec_of_iso(ts: str) -> int:
    return to_sec(ts.split("T")[1])


def in_window(sec: int, start: str, end: str) -> bool:
    """True if sec falls in [start, end). Handles windows that wrap midnight, like 22:00-06:00."""
    a, b = to_sec(start), to_sec(end)
    sec = sec % 86400
    return a <= sec < b if a <= b else sec >= a or sec < b
