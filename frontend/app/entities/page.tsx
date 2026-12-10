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

  // When each entity was seen, in seconds since midnight, for the 24 h strips.
  const seenAt = useMemo(() => {
    const m = new Map<string, number[]>();
    for (const f of timeline || []) for (const id of f.e || []) if (id) m.set(id, [...(m.get(id) || []), f.s]);
    return m;
  }, [timeline]);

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
  // People and vehicles first; gates, doors and other fixtures last. Stable within a kind (first seen first).
  const ORDER = ["person", "vehicle", "animal", "hazard", "object"];
  const rank = (k: string) => (ORDER.indexOf(k) + 1 || ORDER.length + 1);
  const shown = entities.filter((e) => kind === "all" || e.kind === kind).sort((a, b) => rank(a.kind) - rank(b.kind));
  const selected = entities.find((e) => e.entity_id === sel);
  const statusOf = (e: Entity) =>
    e.known_as ? "resident" : e.expected ? "expected" : e.kind === "animal" ? "wildlife" : e.kind === "person" || e.kind === "vehicle" ? "unknown" : e.kind;

  return (
    <div>
      <PageTitle eyebrow={`${entities.length} tracked`} title="Entities" />
      <p className="-mt-2 mb-4 text-sm text-text-2">One ID per real thing, matched across frames by colour, make, model, clothing and plate.</p>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter by kind">
        {KINDS.map((k) => (
          <button key={k} className={`btn ${kind === k ? "" : "btn-ghost"}`} onClick={() => setKind(k)} aria-pressed={kind === k}>{k}</button>
        ))}
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="mono text-[10px] tracking-wider text-muted uppercase">
              <tr className="border-b border-line">
                <th className="px-3 py-2 text-left font-normal">ID</th>
                <th className="px-3 py-2 text-left font-normal">Name</th>
                <th className="px-3 py-2 text-left font-normal">Status</th>
                <th className="px-3 py-2 text-left font-normal">00:00 · seen · 24:00</th>
                <th className="px-3 py-2 text-right font-normal">Frames</th>
                <th className="px-3 py-2 text-right font-normal">Entries</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((e) => {
                const st = statusOf(e);
                return (
                  <tr key={e.entity_id} onClick={() => setSel(e.entity_id)} aria-selected={sel === e.entity_id}
                    className={`cursor-pointer border-b border-line last:border-0 hover:bg-surface-2 ${sel === e.entity_id ? "bg-surface-2" : ""}`}>
                    <td className="mono px-3 py-2 text-xs text-brand">
                      <button onClick={() => setSel(e.entity_id)} aria-label={`Show ${e.entity_id} ${e.name}`}>{e.entity_id}</button>
                    </td>
                    <td className="px-3 py-2">{e.name}</td>
                    <td className={`mono px-3 py-2 text-[10px] tracking-wider uppercase ${st === "unknown" ? "text-warn" : st === "wildlife" ? "text-info" : st === "resident" || st === "expected" ? "text-ok" : "text-muted"}`}>{st}</td>
                    <td className="px-3 py-2"><DayStrip secs={seenAt.get(e.entity_id) || []} /></td>
                    <td className="mono px-3 py-2 text-right text-xs">{e.sightings.length}</td>
                    <td className="mono px-3 py-2 text-right text-xs">{e.kind === "vehicle" || e.kind === "person" ? e.entries.length : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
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

function DayStrip({ secs }: { secs: number[] }) {
  return (
    <svg viewBox="0 0 240 10" className="h-2.5 w-40" aria-hidden>
      <rect width="240" height="10" fill="#242424" />
      {[60, 120, 180].map((x) => <line key={x} x1={x} x2={x} y1="0" y2="10" stroke="#3d3d3d" />)}
      {secs.map((s, i) => <rect key={i} x={(s / 86400) * 240} width="1.5" height="10" fill="#d95b28" />)}
    </svg>
  );
}
