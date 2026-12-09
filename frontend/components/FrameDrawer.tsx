"use client";

import { useEffect } from "react";
import { mediaUrl } from "@/lib/api";
import { useStore, useTimeline } from "@/lib/store";
import { hhmmss, zoneName } from "./ui";

export default function FrameDrawer() {
  const { frameId, openFrame } = useStore();
  const { data } = useTimeline();
  const idx = data && frameId ? data.findIndex((f) => f.id === frameId) : -1;
  const f = data && idx >= 0 ? data[idx] : null;

  useEffect(() => {
    if (!frameId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") openFrame(null);
      if (data && idx >= 0 && e.key === "ArrowRight" && idx + 1 < data.length) openFrame(data[idx + 1].id);
      if (data && idx > 0 && e.key === "ArrowLeft") openFrame(data[idx - 1].id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [frameId, data, idx, openFrame]);

  if (!frameId) return null;
  const img = mediaUrl(f?.img);
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => openFrame(null)}>
      <aside
        role="dialog"
        aria-label={`Frame ${frameId}`}
        className="h-full w-full max-w-md overflow-y-auto border-l border-line bg-surface p-6 scroll-thin"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between">
          <div>
            <div className="eyebrow">Indexed frame</div>
            <div className="mono mt-2 text-lg">{frameId}</div>
          </div>
          <button className="btn btn-ghost" onClick={() => openFrame(null)} autoFocus>
            Close
          </button>
        </div>
        {!f ? (
          <p className="mt-6 text-sm text-muted">This frame is not in the current scenario. Switch scenario in the header.</p>
        ) : (
          <div className="mt-6 space-y-5">
            {img && <img src={img} alt={f.d} className="w-full rounded border border-line" />}
            <p className="text-lg leading-snug">{f.d}</p>
            <div className="mono rounded border border-line bg-bg p-3 text-xs text-text-2">
              Time {hhmmss(f.s)}, location: {zoneName(f.z)}
            </div>
            <dl className="mono grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
              {[
                ["Mission", f.m],
                ["Phase", f.p],
                ["Battery", `${f.b}%`],
                ["Wind", `${f.w} m/s`],
                ["GPS", f.g ? "ok" : "LOST"],
                ["Position", f.x === null ? "unknown" : `${f.x}, ${f.y} m`],
                ["Heading", `${f.h}°`],
              ].map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted uppercase tracking-wider">{k}</dt>
                  <dd className="text-text">{v}</dd>
                </div>
              ))}
            </dl>
            {f.o && (
              <div>
                <div className="eyebrow">Perceived objects</div>
                <ul className="mt-2 space-y-1 text-sm text-text-2">
                  {f.o.split("; ").map((o, i) => (
                    <li key={i}>
                      {o} {f.e?.[i] && <span className="mono text-xs text-brand">{f.e[i]}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="flex gap-2">
              <button className="btn btn-ghost" disabled={idx <= 0} onClick={() => data && openFrame(data[idx - 1].id)}>
                ← Prev
              </button>
              <button className="btn btn-ghost" disabled={!data || idx + 1 >= data.length} onClick={() => data && openFrame(data[idx + 1].id)}>
                Next →
              </button>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
