"""Write day3's frame wording with Gemini, so the held-out day is not in our own phrasing.

    python -m scripts.make_day3_phrases

For each actor and action in day3, Flash-Lite rewrites the seed phrase as 4 rushed operator notes
(abbreviations, typos, missing words, one note that drops the colour or clothing). The facts must stay:
we check that at least 3 of the 4 still name the colour or item (abbreviations count), and fall back to the seed otherwise.
Output: data/scenarios/day3_phrases.json (committed, so generating day3 is reproducible offline).
"""
import json

from pydantic import BaseModel

from backend.llm.gemini import get_llm
from backend.sim import scenarios

PROMPT = """You are a tired security operator typing quick notes while watching a drone feed.
Rewrite this observation as 4 different short notes, the way a real person would type them in a hurry:
abbreviations (ppl, nr, w/, @), a typo or two, missing articles, different word order, different words
for the same thing. Keep every fact (what it is, colour, clothing, what it is doing). Exactly one of the
four may leave out the colour or clothing, as if the operator could not see it.
Do not add new facts, places or numbers.

Observation: "{seed}"
"""


class Notes(BaseModel):
    notes: list[str]


def key_words(actor) -> list[str]:
    a = actor.attributes
    value = a.get("clothing") or a.get("color") or ""
    return value.lower().split()  # "green parka" -> ["green", "parka"]


def skeleton(word: str) -> str:
    return word[0] + "".join(c for c in word[1:] if c not in "aeiou")  # "yellow" -> "yllw", "green" -> "grn"


def keeps(note: str, words: list[str]) -> bool:
    """The note still names the colour or the item, spelt out or abbreviated ("grn", "yllw")."""
    tokens = note.lower().replace("/", " ").split()
    return any(w in note.lower() or any(skeleton(t) == skeleton(w) for t in tokens) for w in words)


def main():
    # Build from the seed phrases, not from a previous rewrite.
    path = scenarios.DAY3_PHRASES
    if path.exists():
        path.rename(path.with_suffix(".json.bak"))
    actors = scenarios.day3_actors()
    out, kept, total = {}, 0, 0
    for actor in actors:
        words = key_words(actor)
        for action, seeds in actor.phrases.items():
            res, model, _ = get_llm().complete_json("day3_phrases", PROMPT.format(seed=seeds[0]), Notes, temperature=0.9)
            notes = [n.strip() for n in res.notes if n.strip()][:4]
            ok = not words or sum(keeps(n, words) for n in notes) >= 3
            total += 1
            kept += ok
            out.setdefault(actor.id, {})[action] = notes if (ok and len(notes) == 4) else seeds
            print(f"{actor.id}.{action} [{model}] {'ok' if ok else 'FALLBACK to seed'}: {notes}")
    path.write_text(json.dumps(out, indent=1))
    print(f"{kept}/{total} rewrites kept the key attribute; written to {path}")


if __name__ == "__main__":
    main()
