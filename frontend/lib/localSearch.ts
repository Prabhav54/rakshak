// Offline fallback for the frame index: the same idea as backend/index/query.py, run in the browser
// over the bundled timeline. The live API (SQLite FTS5 + embeddings) is used whenever it answers.
import type { TFrame } from "./types";

const SYN: Record<string, string[]> = {
  truck: ["pickup truck", "truck", "pickup", "f150", "f-150"],
  car: ["car", "sedan", "hatchback", "tesla"],
  vehicle: ["pickup", "truck", "car", "sedan", "van", "hatchback", "tesla"],
  person: ["person", "woman", "man", "someone", "courier", "worker", "cyclist", "figure"],
  people: ["person", "woman", "man", "someone", "courier", "worker", "cyclist", "figure"],
  animal: ["deer", "fox", "dog", "cat"],
  package: ["package", "parcel", "box"],
  smoke: ["smoke", "fire"],
};
const ZONES: Record<string, string> = {
  gate: "main_gate", street: "street", driveway: "driveway", garage: "garage", porch: "front_porch", lawn: "front_lawn",
  pool: "pool", backyard: "backyard",
};

const toSec = (t: string) => {
  const [h, m] = t.replace(".", ":").split(":").map(Number);
  return h * 3600 + (m || 0) * 60;
};

export function localSearch(frames: TFrame[], q: string) {
  const s = q.toLowerCase();
  let start = 0,
    end = 86400;
  const between = s.match(/between (\d{1,2}[:.]\d{2}) and (\d{1,2}[:.]\d{2})/);
  if (between) {
    start = toSec(between[1]);
    end = toSec(between[2]);
  } else {
    const after = s.match(/(?:after|since|from) (\d{1,2}[:.]\d{2})/);
    const before = s.match(/(?:before|until) (\d{1,2}[:.]\d{2})/);
    if (after) start = toSec(after[1]);
    if (before) end = toSec(before[1]);
  }
  let terms: string[] | null = null;
  for (const [k, v] of Object.entries(SYN)) if (new RegExp(`\\b${k}s?\\b`).test(s)) terms = v;
  let zone: string | null = null;
  for (const [k, v] of Object.entries(ZONES)) if (new RegExp(`\\b${k}\\b`).test(s) && k !== "gate") zone = v;
  if (!zone && /\bgate\b/.test(s) && terms) zone = "main_gate";
  const ent = s.match(/\b([pvaoh]-\d{3})\b/)?.[1]?.toUpperCase();
  const words = !terms && !zone && !ent ? s.replace(/^(show|find|list)( me)?( all)?/, "").split(/\W+/).filter((w) => w.length > 2) : [];

  const hits = frames.filter((f) => {
    if (f.s < start || f.s >= end) return false;
    if (zone && f.z !== zone) return false;
    if (ent && !(f.e || []).includes(ent)) return false;
    const text = `${f.d} ${f.o || ""}`.toLowerCase();
    if (terms && !terms.some((t) => text.includes(t))) return false;
    if (words.length && !words.some((w) => text.includes(w))) return false;
    return true;
  });
  return { filters: { start, end, terms, zone, entity: ent, words }, frames: hits, episodes: episodes(hits) };
}

export function episodes(frames: TFrame[]) {
  const out: { from: number; to: number; zone: string; description: string; frames: string[]; entities: string }[] = [];
  // Same grouping as backend/index/query.py: fixed objects (O-) don't split a row.
  const keys: string[] = [];
  for (const f of frames) {
    const ids = (f.e || []).filter(Boolean);
    const key = ids.filter((x) => !x.startsWith("O-")).sort().join(",");
    const last = out[out.length - 1];
    if (last && last.zone === f.z && keys[keys.length - 1] === key && f.s - last.to <= 90) {
      last.to = f.s;
      last.frames.push(f.id);
      last.entities = [...new Set([...last.entities.split(",").filter(Boolean), ...ids])].sort().join(",");
    } else {
      out.push({ from: f.s, to: f.s, zone: f.z, description: f.d, frames: [f.id], entities: ids.sort().join(",") });
      keys.push(key);
    }
  }
  return out;
}
