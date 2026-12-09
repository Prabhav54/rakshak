"use client";

import type { Severity } from "@/lib/types";
import { useStore } from "@/lib/store";

export function hhmm(sec: number) {
  const s = ((sec % 86400) + 86400) % 86400;
  return `${String(Math.floor(s / 3600)).padStart(2, "0")}:${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}`;
}

export function hhmmss(sec: number) {
  return `${hhmm(sec)}:${String(sec % 60).padStart(2, "0")}`;
}

export const zoneName = (z: string | null | undefined) => (z ? z.replace("perimeter_", "").replace(/_/g, " ") : "-");

const SEV: Record<Severity, { color: string; icon: string; bg: string }> = {
  INFO: { color: "text-info", icon: "i", bg: "bg-info/10 border-info/40" },
  WARNING: { color: "text-warn", icon: "!", bg: "bg-warn/10 border-warn/40" },
  CRITICAL: { color: "text-critical", icon: "!!", bg: "bg-critical/10 border-critical/50" },
  EMERGENCY: { color: "text-critical", icon: "▲", bg: "bg-critical/20 border-critical" },
};

export const SEV_ORDER: Record<Severity, number> = { EMERGENCY: 0, CRITICAL: 1, WARNING: 2, INFO: 3 };

export function SeverityBadge({ s }: { s: Severity }) {
  const v = SEV[s];
  return (
    <span className={`mono inline-flex items-center gap-1.5 rounded-sm border px-1.5 py-0.5 text-[11px] tracking-wider ${v.bg} ${v.color}`}>
      <span aria-hidden className="font-bold">{v.icon}</span>
      {s}
    </span>
  );
}

export function SourceBadge({ source, confidence }: { source: string; confidence?: number }) {
  const llm = source === "llm";
  return (
    <span
      className={`mono rounded-sm border px-1.5 py-0.5 text-[11px] tracking-wider ${llm ? "border-brand/60 bg-brand-tint text-brand" : "border-line text-muted"}`}
      title={llm ? "Raised by the LLM reasoner from patterns across the day" : "Raised by a deterministic rule"}
    >
      {llm ? `LLM REASONER${confidence !== undefined ? ` ${Math.round(confidence * 100)}%` : ""}` : "RULE"}
    </span>
  );
}

export function FrameChip({ id }: { id: string }) {
  const { openFrame } = useStore();
  return (
    <button
      onClick={() => openFrame(id)}
      className="mono rounded-sm border border-line bg-surface-2 px-1.5 py-0.5 text-[11px] text-text-2 hover:border-brand hover:text-brand"
      title="Open this frame"
    >
      {id}
    </button>
  );
}

export function Eyebrow({ children }: { children: React.ReactNode }) {
  return <div className="eyebrow">{children}</div>;
}

export function PageTitle({ eyebrow, title, accent, children }: { eyebrow: string; title: string; accent?: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="mt-2 text-3xl font-medium tracking-tight">
          {title} {accent && <span className="font-serif italic text-brand">{accent}</span>}
        </h1>
      </div>
      {children}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="mono py-10 text-center text-xs tracking-widest text-muted">{label.toUpperCase()}…</div>;
}

export function Kpi({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="card px-4 py-3" title={hint}>
      <div className="mono text-[10px] tracking-[0.14em] text-muted uppercase">{label}</div>
      <div className="mono mt-1 text-2xl">{value}</div>
    </div>
  );
}
