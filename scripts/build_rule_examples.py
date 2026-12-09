"""Compile the example rules shown on the Rules page once, so they work offline too."""
import json

from backend.agent.rule_compiler import EXAMPLES_PATH, compile_rule

EXAMPLES = [
    "Alert me if anyone is near the pool after 10pm",
    "Tell me whenever a vehicle leaves through the gate",
    "Warn me if a parcel disappears from the porch",
    "Let me know if someone stays on the driveway for more than 5 minutes at night",
]

if __name__ == "__main__":
    out = json.loads(EXAMPLES_PATH.read_text()) if EXAMPLES_PATH.exists() else {}
    for text in EXAMPLES:
        if text.lower() in out and out[text.lower()].get("ok"):
            continue
        res = compile_rule(text)
        out[text.lower()] = res
        EXAMPLES_PATH.write_text(json.dumps(out, indent=1))
        print(text, "->", res.get("ok"), res.get("error") or {k: v["would_fire"] for k, v in res.get("backtest", {}).items()})
