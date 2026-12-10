"use client";

import { useEffect, useState } from "react";
import { PageTitle, SeverityBadge } from "@/components/ui";
import { live } from "@/lib/api";
import { useStore } from "@/lib/store";
import type { Severity } from "@/lib/types";

interface Step {
  frame_id: string; time: string; zone: string; perceived_by: string; visibility: string;
  objects: { label: string; kind: string; color?: string; make?: string; model?: string; clothing?: string; action?: string }[];
  entities: { id: string; name: string; new: boolean; first_seen: string; sightings: number; status: string; carrying?: string[] }[];
  events: { type: string; entity_id: string | null; zone: string | null }[];
  logs: string[];
  alerts: { severity: Severity; message: string; rule_id: string; recommendation: string; incident: string | null; minor: boolean }[];
  suppressed: { reason: string; rule_id: string }[];
}
interface Frame { description: string; zone: string }

const ZONES = ["main_gate", "driveway", "garage", "front_porch", "front_lawn", "backyard", "pool", "street",
  "perimeter_fence_north", "perimeter_fence_east", "perimeter_fence_south", "perimeter_fence_west"];
// [label, time, frames]. The times sit after day 1's 00:00 loitering incident, so memory has something to say.
const SAMPLES: [string, string, Frame[]][] = [
  ["Hoodie returns at night", "02:14", [
    { description: "a person in a dark hoodie standing at the main gate", zone: "main_gate" },
    { description: "the person in the dark hoodie is trying the gate latch", zone: "main_gate" },
  ]],
  ["Crowbar at the fence", "02:14", [{ description: "someone in a black hoodie with a crowbar climbing over the fence", zone: "perimeter_fence_north" }]],
  ["Handyman's F150 again", "17:50", [{ description: "blue Ford F-150 pickup driving in through the main gate", zone: "main_gate" }]],
  ["Someone by the pool", "16:30", [{ description: "a man in a black jacket walking along the pool edge", zone: "pool" }]],
  ["Fox in the yard", "23:30", [{ description: "a fox trotting across the backyard", zone: "backyard" }]],
];
const IMAGES = ["bay_truck", "bay_forklift", "bay_passing_car", "street_houses", "street_cars", "street_trees"];

export default function TryPage() {
  const { scenario } = useStore();
  const [time, setTime] = useState("23:30");
  const [frames, setFrames] = useState<Frame[]>([]);
  const [draft, setDraft] = useState<Frame>({ description: "", zone: "main_gate" });
  const [steps, setSteps] = useState<Step[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run(list: Frame[], at = time) {
    if (!list.length) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await live<{ steps: Step[] }>("/api/inject", { scenario, time: at, frames: list });
      setSteps(r.steps);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "";
      setErr(msg.includes("did not answer") ? "The live API did not answer; this page needs it. The other pages work from the snapshot." : msg);
    } finally {
      setBusy(false);
    }
  }
  const add = (f: Frame) => f.description.trim() && setFrames((l) => [...l, f].slice(0, 6));

  return (
    <div>
      <PageTitle eyebrow={`Live · on ${scenario} · your own copy of memory`} title="Try it" />
      <p className="-mt-2 mb-5 text-sm text-text-2">Type what the drone sees; memory is rebuilt up to your time and your frames run through the same pipeline.</p>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <section className="card space-y-3 p-4">
          <div className="eyebrow">Inject frames</div>
          <div className="flex flex-wrap gap-1.5">
            {SAMPLES.map(([label, at, f]) => (
              <button key={label} className="mono rounded-sm border border-line px-2 py-1 text-[11px] text-text-2 hover:border-brand"
                onClick={() => { setTime(at); setFrames(f); run(f, at); }}>{label} · {at}</button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="mono text-xs text-muted">at <input type="time" value={time} onChange={(e) => setTime(e.target.value)} className="input ml-1" aria-label="Time of the first frame" /></label>
            <select className="input" value={draft.zone} onChange={(e) => setDraft({ ...draft, zone: e.target.value })} aria-label="Zone">
              {ZONES.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
            </select>
          </div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); add(draft); setDraft({ ...draft, description: "" }); }}>
            <input className="input min-w-0 flex-1" maxLength={240} value={draft.description} placeholder="a grey sedan slowing down outside the gate"
              onChange={(e) => setDraft({ ...draft, description: e.target.value })} aria-label="Frame description" />
            <button className="btn btn-ghost">Add</button>
          </form>
          <ol className="space-y-1">
            {frames.map((f, i) => (
              <li key={i} className="mono flex items-center gap-2 text-xs">
                <span className="text-muted">+{i * 5}s</span><span className="text-brand">{f.zone}</span>
                <span className="flex-1 text-text-2">{f.description}</span>
                <button aria-label="Remove frame" className="text-muted hover:text-critical" onClick={() => setFrames((l) => l.filter((_, k) => k !== i))}>×</button>
              </li>
            ))}
          </ol>
          <div className="flex gap-2">
            <button className="btn" disabled={busy || !frames.length} onClick={() => run(frames)}>{busy ? "Running…" : "Run"}</button>
            <button className="btn btn-ghost" onClick={() => { setFrames([]); setSteps(null); }}>Clear</button>
          </div>
          {err && <p className="text-sm text-warn">{err}</p>}
          <ImagePanel onUse={(f) => add(f)} />
        </section>

        <section aria-live="polite">
          {!steps ? <div className="card p-6 text-sm text-muted">Results appear here, one card per frame.</div> : (
            <ol className="space-y-3">
              {steps.map((s) => (
                <li key={s.frame_id} className="card p-4">
                  <div className="mono flex flex-wrap gap-2 text-[11px] text-muted">
                    <span>{s.time}</span><span className="text-brand">{s.zone}</span><span>read by {s.perceived_by}</span>
                  </div>
                  <Row label="Saw">{s.objects.map((o) => [o.color, o.make, o.model, o.label, o.clothing && `in ${o.clothing}`, o.action && `(${o.action})`].filter(Boolean).join(" ")).join("; ") || "nothing"}</Row>
                  <Row label="Memory">
                    {s.entities.map((e) => (
                      <span key={e.id} className="mr-3">
                        <span className="mono text-brand">{e.id}</span> {e.name}{" "}
                        <span className="text-muted">{e.new ? "new" : `remembered since ${e.first_seen}, ${e.sightings} sightings`} · {e.status}</span>
                        {!!e.carrying?.length && <span className="text-critical"> · carrying {e.carrying.join(", ")}</span>}
                      </span>
                    ))}
                  </Row>
                  <Row label="Events">{s.events.map((e) => `${e.type}${e.entity_id ? ` ${e.entity_id}` : ""}`).join(", ") || "-"}</Row>
                  <Row label="Log">{s.logs.join(" ") || "-"}</Row>
                  <div className="mt-2 space-y-2">
                    {s.alerts.map((a, i) => a.minor ? (
                      <p key={i} className="mono text-xs text-muted">{a.rule_id} also matched ({a.message}); added to incident {a.incident} instead of a new alert</p>
                    ) : (
                      <div key={i} className="rounded-sm border border-line p-2.5">
                        <p className="text-sm"><SeverityBadge s={a.severity} /> {a.message} <span className="mono text-[11px] text-muted">{a.rule_id}</span></p>
                        {a.recommendation && <p className="mt-1 text-sm text-text-2"><span className="mono mr-2 text-[10px] tracking-wider text-muted uppercase">Recommended</span>{a.recommendation}</p>}
                        {a.incident && <p className="mono mt-1 text-[11px] text-brand">joins incident {a.incident} from earlier today (one incident, one alert)</p>}
                      </div>
                    ))}
                    {!s.alerts.length && s.suppressed.map((d, i) => <p key={i} className="mono text-xs text-ok">no alert: {d.reason} ({d.rule_id})</p>)}
                    {!s.alerts.length && !s.suppressed.length && <p className="mono text-xs text-muted">no rule matched</p>}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="mt-1.5 flex gap-3 text-sm">
      <span className="mono w-16 shrink-0 text-[10px] tracking-wider text-muted uppercase">{label}</span>
      <span className="min-w-0">{children}</span>
    </div>
  );
}

function ImagePanel({ onUse }: { onUse: (f: Frame) => void }) {
  const [res, setRes] = useState<{ caption: string; zone: string; model: string; objects: { label: string; color?: string; action?: string }[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => () => { if (preview?.startsWith("blob:")) URL.revokeObjectURL(preview); }, [preview]);

  async function send(blob: Blob, url: string) {
    if (blob.size > 2_000_000) { setErr("Images up to 2 MB, please."); return; }
    setPreview(url);
    setBusy(true);
    setErr(null);
    setRes(null);
    const b64 = await new Promise<string>((ok) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.readAsDataURL(blob); });
    try {
      setRes(await live("/api/analyse-image", { image_b64: b64 }));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="border-t border-line pt-3">
      <div className="eyebrow">Analyse an image</div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {IMAGES.map((n) => (
          <button key={n} onClick={async () => send(await (await fetch(`/samples/${n}.jpg`)).blob(), `/samples/${n}.jpg`)}
            className="overflow-hidden rounded-sm border border-line hover:border-brand" aria-label={`Analyse sample ${n.replace(/_/g, " ")}`}>
            <img src={`/samples/${n}.jpg`} alt="" className="h-12 w-20 object-cover" />
          </button>
        ))}
        <label className="mono flex cursor-pointer items-center rounded-sm border border-dashed border-line px-3 text-[11px] text-muted hover:border-brand">
          upload ≤2 MB
          <input type="file" accept="image/jpeg,image/png" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) send(f, URL.createObjectURL(f)); }} />
        </label>
      </div>
      {busy && <p className="mono mt-2 text-xs text-muted">asking the vision model…</p>}
      {err && <p className="mt-2 text-sm text-warn">{err}</p>}
      {res && (
        <div className="mt-3 flex gap-3">
          {preview && <img src={preview} alt="Analysed" className="h-24 w-40 shrink-0 rounded-sm object-cover" />}
          <div className="text-sm">
            <p>{res.caption}</p>
            <p className="mono mt-1 text-[11px] text-muted">{res.objects.map((o) => [o.color, o.label, o.action && `(${o.action})`].filter(Boolean).join(" ")).join("; ")} · {res.model}</p>
            <button className="btn btn-ghost mt-2" onClick={() => onUse({ description: res.caption, zone: "driveway" })}>Inject as a frame</button>
          </div>
        </div>
      )}
    </div>
  );
}
