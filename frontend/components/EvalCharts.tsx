"use client";

import { useState } from "react";

// Two series on the dark card surface; checked with the dataviz validator (CVD dE 26.6, contrast >= 3:1).
const RECALL = "#d95b28";
const PRECISION = "#3987e5";

interface Tip { x: number; y: number; text: string }

function Tooltip({ tip }: { tip: Tip | null }) {
  if (!tip) return null;
  return (
    <div className="mono pointer-events-none absolute z-10 rounded-sm border border-line bg-bg px-2 py-1 text-[11px] whitespace-nowrap text-text shadow"
      style={{ left: tip.x + 12, top: tip.y - 8 }}>{tip.text}</div>
  );
}

/** Recall and precision per variant: two thin bars per row on one 0-100% axis. */
export function PrecisionRecallChart({ rows }: { rows: { name: string; recall: number; precision: number; tp: number; truth: number; fp: number }[] }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const W = 600, labelW = 215, rowH = 34, top = 18, plotW = W - labelW - 44;
  const H = top + rows.length * rowH + 22;
  const x = (v: number) => labelW + v * plotW;
  const move = (e: React.MouseEvent, text: string) => {
    const box = (e.currentTarget.closest("div") as HTMLElement).getBoundingClientRect();
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, text });
  };
  return (
    <div className="relative" onMouseLeave={() => setTip(null)}>
      <Legend items={[["Recall", RECALL], ["Precision", PRECISION]]} />
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Recall and precision per variant">
        {[0, 0.25, 0.5, 0.75, 1].map((g) => (
          <g key={g}>
            <line x1={x(g)} x2={x(g)} y1={top - 6} y2={H - 20} stroke="#3d3d3d" strokeDasharray={g ? "2 4" : undefined} />
            <text x={x(g)} y={H - 6} textAnchor="middle" className="fill-[#999] font-mono text-[10px]">{g * 100}%</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const y = top + i * rowH;
          return (
            <g key={r.name}>
              <text x={labelW - 10} y={y + 14} textAnchor="end" className="fill-[#d6d6d6] text-[12px]">{r.name}</text>
              {([["Recall", r.recall, RECALL, 0, `recall ${Math.round(r.recall * 100)}% · found ${r.tp} of ${r.truth}`],
                 ["Precision", r.precision, PRECISION, 11, `precision ${Math.round(r.precision * 100)}% · ${r.fp} false positive${r.fp === 1 ? "" : "s"}`]] as const)
                .map(([k, v, c, dy, text]) => (
                  <g key={k} onMouseMove={(e) => move(e, `${r.name}: ${text}`)}>
                    <rect x={labelW} y={y + dy} width={Math.max(2, v * plotW)} height={9} rx={2} fill={c} />
                    <rect x={labelW} y={y + dy - 1} width={plotW} height={11} fill="transparent" />
                    <text x={x(v) + 5} y={y + dy + 8} className="fill-[#d6d6d6] font-mono text-[10px]">{Math.round(v * 100)}%</text>
                  </g>
                ))}
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** Seconds from the start of each expected alert's window to the alert, for the shipped agent. */
export function TimeToAlertChart({ rows }: { rows: { kind: string; delay_s: number | null; found: boolean; source: string | null }[] }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const W = 560, labelW = 190, rowH = 22, top = 8, plotW = W - labelW - 60;
  const max = Math.max(60, ...rows.map((r) => r.delay_s ?? 0));
  const step = max > 900 ? 300 : max > 300 ? 120 : 60;
  const ticks = Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => i * step);
  const H = top + rows.length * rowH + 22;
  const x = (v: number) => labelW + (v / max) * plotW;
  return (
    <div className="relative" onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Time to alert per expected alert">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top - 4} y2={H - 20} stroke="#3d3d3d" strokeDasharray={t ? "2 4" : undefined} />
            <text x={x(t)} y={H - 6} textAnchor="middle" className="fill-[#999] font-mono text-[10px]">{t >= 60 ? `${t / 60}m` : `${t}s`}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const y = top + i * rowH;
          return (
            <g key={r.kind + i}
              onMouseMove={(e) => {
                const box = (e.currentTarget.closest("div") as HTMLElement).getBoundingClientRect();
                setTip({ x: e.clientX - box.left, y: e.clientY - box.top,
                  text: r.found ? `${r.kind}: ${r.delay_s}s after the window opened (${r.source})` : `${r.kind}: missed` });
              }}>
              <rect x={0} y={y} width={W} height={rowH} fill="transparent" />
              <text x={labelW - 10} y={y + 14} textAnchor="end" className="fill-[#d6d6d6] font-mono text-[11px]">{r.kind}</text>
              {r.found && r.delay_s !== null ? (
                <>
                  <rect x={labelW} y={y + 5} width={Math.max(3, (r.delay_s / max) * plotW)} height={10} rx={2} fill={RECALL} />
                  <text x={x(r.delay_s) + 5} y={y + 14} className="fill-[#d6d6d6] font-mono text-[10px]">{r.delay_s}s</text>
                </>
              ) : (
                <text x={labelW + 2} y={y + 14} className="fill-[#ef4444] font-mono text-[10px]">✗ missed</text>
              )}
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

function Legend({ items }: { items: [string, string][] }) {
  return (
    <div className="mono mb-1 flex gap-4 text-[11px] text-text-2">
      {items.map(([label, c]) => (
        <span key={label} className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{label}</span>
      ))}
    </div>
  );
}
