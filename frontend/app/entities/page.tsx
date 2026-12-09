"use client";

import { useMemo, useState } from "react";
import { FrameChip, Loading, PageTitle, hhmm, zoneName } from "@/components/ui";
import { useScenarioData, useTimeline } from "@/lib/store";
import type { Entity } from "@/lib/types";

const KINDS = ["all", "person", "vehicle", "animal", "object", "hazard"];

export default function EntitiesPage() {
  const { data: entities } = useScenarioData<Entity[]>("entities");
  const { data: timeline } = useTimeline();
  const [kind, setKind] = useState("all");
  const [sel, setSel] = useState<string | null>(null);

  const sightings = useMemo(() => {
    if (!timeline || !sel) return [];
    const frames = timeline.filter((f) => (f.e || []).includes(sel));
    const eps: { from: number; to: number; zone: string; d: string; first: string; n: number }[] = [];
    for (const f of frames) {
      const last = eps[eps.length - 1];
      if (last && last.zone === f.z && f.s - last.to <= 240) {
        last.to = f.s;
        last.n++;
      } else eps.push({ from: f.s, to: f.s, zone: f.z, d: f.d, first: f.id, n: 1 });
    }
    return eps;
  }, [timeline, sel]);

  if (!entities) return <Loading />;
  const shown = entities.filter((e) => kind === "all" || e.kind === kind);
  const selected = entities.find((e) => e.entity_id === sel);

  return (
    <div>
      <PageTitle eyebrow={`Entity memory · ${entities.length} tracked`} title="Who and what it" accent="remembers" />
      <p className="-mt-2 mb-5 max-w-3xl text-sm text-text-2">
        Objects from every frame are matched to remembered entities by attributes (colour, make, model, clothing, plate) with a small
        points system. That is how the same blue F150 keeps one ID across a morning visit and an evening return.
      </p>
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by kind">
        {KINDS.map((k) => (
          <button key={k} className={`btn ${kind === k ? "" : "btn-ghost"}`} onClick={() => setKind(k)} aria-pressed={kind === k}>
            {k}
          </button>
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-[1fr_1fr]">
        <ul className="grid gap-3 sm:grid-cols-2">
          {shown.map((e) => {
            const status = e.known_as ? "resident" : e.expected ? "expected" : e.kind === "animal" ? "wildlife" : e.kind === "person" || e.kind === "vehicle" ? "unknown" : e.kind;
            return (
              <li key={e.entity_id}>
                <button
                  onClick={() => setSel(e.entity_id)}
                  aria-pressed={sel === e.entity_id}
                  className={`card w-full p-3 text-left hover:border-brand ${sel === e.entity_id ? "border-brand" : ""}`}
                >
                  <div className="flex items-center justify-between">
                    <span className="mono text-xs text-brand">{e.entity_id}</span>
                    <span className={`mono text-[10px] tracking-wider uppercase ${status === "unknown" ? "text-warn" : status === "wildlife" ? "text-info" : status === "resident" || status === "expected" ? "text-ok" : "text-muted"}`}>{status}</span>
                  </div>
                  <div className="mt-1 font-medium">{e.name}</div>
                  <div className="mono mt-2 text-[11px] text-muted">
                    {e.first_seen.slice(11, 16)}–{e.last_seen.slice(11, 16)} · {e.sightings.length} frames
                    {e.kind === "vehicle" && ` · ${e.entries.length === 0 ? "no entries" : e.entries.length === 1 ? "1 entry" : `${e.entries.length} entries`}`}
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
        <div className="lg:sticky lg:top-20 lg:self-start">
          {!selected ? (
            <div className="card p-6 text-sm text-muted">Pick an entity to see its full history.</div>
          ) : (
            <div className="card p-5">
              <div className="mono text-xs text-brand">{selected.entity_id}</div>
              <h2 className="mt-1 text-2xl">{selected.name}</h2>
              {(selected.known_as || selected.expected) && <p className="mt-1 text-sm text-ok">{selected.known_as || `Expected: ${selected.expected}`}</p>}
              <dl className="mono mt-4 grid grid-cols-2 gap-2 text-xs">
                {Object.entries(selected.signature).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-muted uppercase">{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
                <dt className="text-muted uppercase">entries</dt>
                <dd>{selected.entries.map((t) => t.slice(11, 16)).join(", ") || "-"}</dd>
                <dt className="text-muted uppercase">exits</dt>
                <dd>{selected.exits.map((t) => t.slice(11, 16)).join(", ") || "-"}</dd>
                <dt className="text-muted uppercase">zones</dt>
                <dd>{selected.zones_visited.map(zoneName).join(", ")}</dd>
              </dl>
              <div className="eyebrow mt-6">Sightings timeline</div>
              <ol className="mt-3 max-h-[420px] space-y-2 overflow-y-auto border-l border-line pl-4 scroll-thin">
                {sightings.map((s, i) => (
                  <li key={i} className="relative text-sm">
                    <span className="absolute top-1.5 -left-[21px] h-2 w-2 rounded-full bg-brand" />
                    <span className="mono text-xs text-muted">
                      {hhmm(s.from)}
                      {s.to !== s.from && `–${hhmm(s.to)}`} · {zoneName(s.zone)} · {s.n} frames
                    </span>
                    <div className="flex items-start gap-2">
                      <span className="flex-1 text-text-2">{s.d}</span>
                      <FrameChip id={s.first} />
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
