"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { FrameChip, Loading, PageTitle, hhmm, zoneName } from "@/components/ui";
import { API, live } from "@/lib/api";
import { localSearch } from "@/lib/localSearch";
import { useStore, useTimeline } from "@/lib/store";

const EXAMPLES = ["show all truck events", "people at the gate after 22:00", "package", "between 15:00 and 16:00", "animals", "smoke", "V-003", "someone taking a parcel"];

interface Episode {
  from: string;
  to: string;
  zone: string;
  description: string;
  frames: string[];
  entity_ids?: string | null;
  n_frames: number;
}
interface Result {
  mode: string;
  count: number;
  filters: Record<string, unknown>;
  episodes: Episode[];
  frames: { frame_id: string; time: string; zone: string; description: string; score?: number }[];
  where: "live index" | "offline snapshot";
}

function Explorer() {
  const params = useSearchParams();
  const { scenario, live: isLive } = useStore();
  const { data: timeline } = useTimeline();
  const [q, setQ] = useState(params.get("q") || "show all truck events");
  const [semantic, setSemantic] = useState(false);
  const [res, setRes] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(
    // byMeaning is passed in by the example chips, which set the checkbox in the same click.
    async (question: string, byMeaning: boolean = semantic) => {
      setBusy(true);
      try {
        if (API && isLive !== false) {
          if (byMeaning) {
            const rows = await live<Result["frames"]>(`/api/${scenario}/semantic?q=${encodeURIComponent(question)}`, undefined, 15000);
            setRes({ mode: "semantic", count: rows.length, filters: { text: question }, episodes: [], frames: rows, where: "live index" });
          } else {
            const r = await live<Omit<Result, "where">>(`/api/${scenario}/query?q=${encodeURIComponent(question)}`, undefined, 15000);
            setRes({ ...r, where: "live index" });
          }
          return;
        }
      } catch {
        /* fall through to the offline search */
      } finally {
        setBusy(false);
      }
      if (timeline) {
        const r = localSearch(timeline, question);
        setRes({
          mode: "filters",
          count: r.frames.length,
          filters: r.filters as Record<string, unknown>,
          where: "offline snapshot",
          episodes: r.episodes.map((e) => ({ ...e, from: hhmm(e.from), to: hhmm(e.to), n_frames: e.frames.length, entity_ids: e.entities })),
          frames: r.frames.slice(0, 300).map((f) => ({ frame_id: f.id, time: hhmm(f.s), zone: f.z, description: f.d })),
        });
      }
    },
    [scenario, semantic, timeline, isLive],
  );

  // Run the default query once the frames for this scenario have loaded.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (timeline) run(q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeline, scenario]);

  return (
    <div>
      <PageTitle eyebrow="Frame index · SQLite FTS5 + Gemini embeddings" title="Every frame," accent="searchable" />
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          run(q);
        }}
      >
        <input className="input min-w-[280px] flex-1 text-base" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Query the frame index" />
        <label className="mono flex items-center gap-2 text-xs text-text-2">
          <input type="checkbox" checked={semantic} onChange={(e) => setSemantic(e.target.checked)} disabled={!API || isLive === false} />
          meaning search
        </label>
        <button className="btn" disabled={busy}>
          {busy ? "Searching" : "Search"}
        </button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((x) => (
          <button
            key={x}
            className="mono rounded-sm border border-line px-2 py-1 text-[11px] text-text-2 hover:border-brand hover:text-brand"
            onClick={() => {
              const byMeaning = x === "someone taking a parcel";
              setQ(x);
              setSemantic(byMeaning);
              run(x, byMeaning);
            }}
          >
            {x}
          </button>
        ))}
      </div>

      {!res ? (
        <Loading label="Searching" />
      ) : (
        <div className="mt-6 space-y-6">
          <div className="mono flex flex-wrap gap-4 text-xs text-muted">
            <span>{res.count} matching frames</span>
            <span>mode: {res.mode}</span>
            <span>source: {res.where}</span>
            <span className="truncate">filters: {JSON.stringify(res.filters)}</span>
          </div>
          {res.episodes.length > 0 && (
            <section>
              <div className="eyebrow">Events (consecutive frames grouped)</div>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="mono text-left text-[11px] tracking-wider text-muted uppercase">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3">Time</th>
                      <th className="pr-3">Zone</th>
                      <th className="pr-3">What</th>
                      <th className="pr-3">Entity</th>
                      <th>Frames</th>
                    </tr>
                  </thead>
                  <tbody>
                    {res.episodes.map((e, i) => (
                      <tr key={i} className="border-b border-line/60 align-top">
                        <td className="mono py-2 pr-3 whitespace-nowrap">
                          {e.from}
                          {e.to !== e.from && `–${e.to}`}
                        </td>
                        <td className="pr-3 whitespace-nowrap">{zoneName(e.zone)}</td>
                        <td className="pr-3">{e.description}</td>
                        <td className="mono pr-3 text-xs text-brand">{e.entity_ids}</td>
                        <td className="whitespace-nowrap">
                          <FrameChip id={e.frames[0]} /> <span className="mono text-[11px] text-muted">×{e.n_frames}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {res.mode === "semantic" && (
            <section>
              <div className="eyebrow">Closest frames by meaning</div>
              <ul className="mt-3 space-y-2">
                {res.frames.map((f) => (
                  <li key={f.frame_id} className="flex flex-wrap items-center gap-3 text-sm">
                    <span className="mono w-12 text-xs text-muted">{f.time}</span>
                    <span className="mono w-12 text-xs text-brand">{f.score?.toFixed(2)}</span>
                    <span className="flex-1">{f.description}</span>
                    <FrameChip id={f.frame_id} />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {res.count === 0 && <p className="text-muted">No frames matched. Try a broader word, or turn on meaning search.</p>}
        </div>
      )}
    </div>
  );
}

export default function FramesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Explorer />
    </Suspense>
  );
}
