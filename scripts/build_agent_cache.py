"""Run the agent once on the suggested questions and keep the answers.

The deployed site answers these from the cache (no quota used), and they still work when the
live API is asleep. Each answer keeps its full tool trace, so the cache is honest about what ran.
"""
import json
import sys
import time

from backend.agent.agent import CACHE_PATH, answer, normalise
from backend.llm.gemini import LLMUnavailable

QUESTIONS = json.loads((CACHE_PATH.parents[1] / "agent_questions.json").read_text())


def main(only: str | None = None):
    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
    for scenario, qs in QUESTIONS.items():
        if only and scenario != only:
            continue
        for q in qs:
            key = f"{scenario}|{normalise(q)}"
            if key in cache and cache[key].get("model") not in (None, "none (fallback)"):
                continue
            try:
                a = answer(scenario, q)
            except LLMUnavailable as e:
                print("  unavailable:", q, str(e)[:80])
                continue
            cache[key] = a
            CACHE_PATH.write_text(json.dumps(cache, indent=1))
            print(f"{scenario} | {q}\n   -> {a['answer'][:160]}  [{a['model']}, {len(a['trace'])} steps]")
            time.sleep(1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
