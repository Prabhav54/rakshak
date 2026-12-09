"""Ask Gemini to draft the alert rules from the DSL spec. Output goes to data/rules.draft.yaml for review."""
import json
from pathlib import Path

from backend.core.site import load_site
from backend.llm.gemini import get_llm

ROOT = Path(__file__).resolve().parents[1]
site = load_site()
site_brief = json.dumps({k: site[k] for k in ("zones", "restricted_after_hours", "quiet_hours", "allowlist", "owner_context")})
site_brief = site_brief.replace('"polygons"', '"_polygons"')
prompt = (ROOT / "prompts" / "rules_draft_v1.md").read_text().replace("{site}", site_brief)
text, model, meta = get_llm().complete_text("rules_draft", prompt, chain="strong")
text = text.strip().removeprefix("```yaml").removeprefix("```").removesuffix("```").strip()
(ROOT / "data" / "rules.draft.yaml").write_text(f"# Drafted by {model} from prompts/rules_draft_v1.md. Reviewed copy: data/rules.yaml\n" + text + "\n")
print(model, meta)
print(text)
