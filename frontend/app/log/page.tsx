"use client";

import { useMemo, useState } from "react";
import { Loading, PageTitle } from "@/components/ui";
import { useScenarioData, useStore } from "@/lib/store";
import type { LogLine, Summaries } from "@/lib/types";

export default function LogPage() {
  const { openFrame } = useStore();
  const { data: logs } = useScenarioData<LogLine[]>("logs");
  const { data: summaries } = useScenarioData<Summaries>("summaries");
  const [q, setQ] = useState("");
  const [view, setView] = useState<"lines" | "windows" | "missions">("lines");
  const shown = useMemo(() => (logs || []).filter((l) => l.text.toLowerCase().includes(q.toLowerCase()) || l.entity_id === q.toUpperCase()), [logs, q]);
  if (!logs || !summaries) return <Loading />;

  return (
    <div>
      <PageTitle eyebrow={`Activity log · ${logs.length} lines`} title="Everything it logged," accent="in plain words">
        <div className="flex gap-2">
          {(["lines", "windows", "missions"] as const).map((v) => (
            <button key={v} className={`btn ${view === v ? "" : "btn-ghost"}`} onClick={() => setView(v)} aria-pressed={view === v}>
              {v === "lines" ? "Log lines" : v === "windows" ? "5-min windows" : "Per mission"}
            </button>
          ))}
        </div>
      </PageTitle>
      <p className="-mt-2 mb-5 max-w-3xl text-sm text-text-2">
        Three levels of the same memory. Log lines are written when something changes. Five-minute windows group them. Mission
        summaries are written by the reasoner at the end of each patrol, and the day digest sits on top. The agent answers from
        whichever level fits the question.
      </p>

      {view === "lines" && (
        <>
          <input className="input mb-4 w-full max-w-md" placeholder="Filter, e.g. F150, gate, P-001" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter log" />
          <ul className="card divide-y divide-line">
            {shown.map((l, i) => (
              <li key={i} className="mono flex items-center gap-4 px-4 py-2 text-sm">
                <span className="w-12 text-xs text-muted">{l.ts.slice(11, 16)}</span>
                <span className="flex-1 text-text">{l.text}</span>
                {l.entity_id && (
                  <button className="text-xs text-brand hover:underline" onClick={() => setQ(l.entity_id!)}>
                    {l.entity_id}
                  </button>
                )}
                <button className="text-xs text-muted hover:text-brand" onClick={() => openFrame(l.frame_id)}>
                  {l.frame_id}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {view === "windows" && (
        <ul className="card divide-y divide-line">
          {summaries.windows.map((w) => (
            <li key={w.from} className="flex gap-4 px-4 py-2.5 text-sm">
              <span className="mono w-28 shrink-0 text-xs text-muted">
                {w.from}–{w.to}
              </span>
              <span className="text-text-2">{w.text}</span>
            </li>
          ))}
        </ul>
      )}
      {view === "missions" && (
        <div className="space-y-3">
          {summaries.day.digest && (
            <div className="card border-brand/50 p-4">
              <div className="eyebrow">Daily digest · {summaries.day.model}</div>
              <p className="mt-2 leading-relaxed">{summaries.day.digest}</p>
            </div>
          )}
          {summaries.missions.map((m) => (
            <div key={m.mission_id} className="card p-4">
              <div className="mono text-xs text-muted">
                {m.mission_id} · {m.from}–{m.to} · written by {m.by === "llm" ? "the reasoner" : "fallback template"}
              </div>
              <p className="mt-2 text-text-2">{m.text}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
