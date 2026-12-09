"""Tests never call Gemini. LLM_OFFLINE_ONLY makes the adapter answer from the cache of real earlier
runs, or fail over to the non-LLM path. So the suite is fast, free and repeatable."""
import os

os.environ["LLM_OFFLINE_ONLY"] = "1"

import pytest  # noqa: E402

from backend.core.pipeline import DayRun  # noqa: E402

_runs = {}


def run_day(name: str, **kw) -> dict:
    key = (name, tuple(sorted(kw.items())))
    if key not in _runs:
        _runs[key] = DayRun(name, verbose=False, write=False, **kw).run()
    return _runs[key]


@pytest.fixture(scope="session")
def day1():
    return run_day("day1")


@pytest.fixture(scope="session")
def day2():
    return run_day("day2")


@pytest.fixture(scope="session")
def day1_rules_only():
    return run_day("day1", use_reasoner=False)


def alerts_of(result, kind):
    return [a for a in result["alerts"] if a["kind"] == kind]


def entity_named(result, *words):
    for e in result["entities"]:
        if all(w.lower() in e["name"].lower() for w in words):
            return e
    return None


def reasoner_ran(result) -> bool:
    return any(t.get("ok") for t in result["reasoner_trace"])
