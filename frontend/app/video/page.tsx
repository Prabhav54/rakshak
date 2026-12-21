"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Markdown } from "@/components/Markdown";
import { Kpi, Loading, PageTitle, SeverityBadge, hhmmss } from "@/components/ui";
import { getData, live, mediaUrl } from "@/lib/api";
import type { Severity } from "@/lib/types";

interface VideoFrame {
  frame_id: string;
  t: number;
  sec: number;
  img: string;
  sent_to_vlm: boolean;
  reason: string;
  description?: string | null;
  entity_ids?: string[];
}
interface Box { id: string; track: string; box: number[] }
interface VideoData {
  name: string;
  source: string;
  fps: number;
  duration_s: number;
  video?: string;
  frames: VideoFrame[];
  others: string[];
  summary?: { one_sentence: string; objects: string[]; model: string };
  stats: { extracted: number; sent_to_vlm: number; calls_saved_pct: number; vlm_model?: string };
  overlay?: { fps: number; width: number; height: number; frames: Box[][] };
  entities?: { entity_id: string; name: string; kind: string; sightings: string[]; signature: Record<string, unknown> }[];
  logs?: { sec: number; text: string; frame_id: string; entity_id?: string }[];
  alerts?: { alert_id: string; severity: Severity; message: string; recommendation: string; evidence_frame_ids: string[] }[];
  experiment?: {
    v2: { distinct_ratio: number; agreement_with_detr: Record<string, number> };
    v3: { distinct_ratio: number; no_change_frames: number; agreement_with_detr: Record<string, number> };
    tracks: number;
    tracks_rejected_by_vlm: { tracks: string[]; said: string }[];
    cascade: { frames: number; old_sent: number; track_sent: number; old_saved_pct: number; track_saved_pct: number };
  };
}
const TITLES: Record<string, string> = { video_bay: "Warehouse loading bay", video_oakpark: "Oak Park fly-over" };
const pct = (x?: number) => (x === undefined || x === null ? "-" : `${Math.round(x * 100)}%`);

export default function VideoPage() {
  const [name, setName] = useState("video_bay");
  const [v, setV] = useState<VideoData | null>(null);
  const [err, setErr] = useState(false);
  useEffect(() => {
    getData<VideoData>(`/api/video?name=${name}`, `video_${name}.json`).then(setV).catch(() => setErr(true));
  }, [name]);
  if (err) return <p className="text-muted">The real-video run is not in this build yet.</p>;
  if (!v || v.name !== name) return <Loading />;
  return <Clip key={v.name} v={v} onSwitch={setName} />;
}

function Clip({ v, onSwitch }: { v: VideoData; onSwitch: (n: string) => void }) {
  const [t, setT] = useState(0);
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const idx = Math.min(v.frames.length - 1, Math.max(0, Math.floor(t * v.fps)));
  const frame = v.frames[idx];
  const said = [...v.frames.slice(0, idx + 1)].reverse().find((f) => f.description)?.description;

  const seek = useCallback((sec: number) => {
    setT(sec);
    if (video.current) {
      video.current.currentTime = sec;
      video.current.pause();
    }
  }, []);
  const seekFrame = useCallback((id: string) => {
    const f = v.frames.find((x) => x.frame_id === id);
    if (f) seek(f.t);
  }, [v.frames, seek]);

  // Draw the tracker's boxes for the current moment over the video.
  useEffect(() => {
    const c = canvas.current;
    if (!c || !v.overlay) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    const w = c.clientWidth, h = c.clientHeight;
    c.width = w;
    c.height = h;
    ctx.clearRect(0, 0, w, h);
    const sx = w / v.overlay.width, sy = h / v.overlay.height;
    const names = Object.fromEntries((v.entities || []).map((e) => [e.entity_id, e.name]));
    ctx.font = "11px ui-monospace, monospace";
    for (const b of v.overlay.frames[idx] || []) {
      const [x1, y1, x2, y2] = b.box;
      const alert = (v.alerts || []).some((a) => a.evidence_frame_ids.includes(frame.frame_id));
      ctx.strokeStyle = alert ? "#EF4444" : "#D95B28";
      ctx.lineWidth = 2;
      ctx.strokeRect(x1 * sx, y1 * sy, (x2 - x1) * sx, (y2 - y1) * sy);
      const label = `${b.id} ${names[b.id] || ""}`.trim();
      const tw = ctx.measureText(label).width + 8;
      ctx.fillStyle = "rgba(26,26,26,.85)";
      ctx.fillRect(x1 * sx, Math.max(0, y1 * sy - 16), tw, 16);
      ctx.fillStyle = "#F0F0F0";
      ctx.fillText(label, x1 * sx + 4, Math.max(11, y1 * sy - 4));
    }
  }, [idx, v, frame.frame_id]);

  const described = v.frames.filter((f) => f.sent_to_vlm);
  // When each alert was raised in the clip, so playback can reveal it like a live feed.
  const alertAt = Object.fromEntries((v.alerts || []).map((a) => [a.alert_id,
    Math.min(...a.evidence_frame_ids.map((id) => v.frames.find((f) => f.frame_id === id)?.t ?? Infinity))]));
  const [toasts, setToasts] = useState<string[]>([]);
  const lastT = useRef(0);
  useEffect(() => {
    const prev = lastT.current;
    lastT.current = t;
    if (t < prev || t - prev > 2) return; // a jump, not playback
    const hit = Object.entries(alertAt).filter(([, at]) => at > prev && at <= t).map(([id]) => id);
    if (hit.length) {
      setToasts((x) => [...hit, ...x].slice(0, 3));
      hit.forEach((id) => setTimeout(() => setToasts((x) => x.filter((y) => y !== id)), 6000));
    }
  }, [t, alertAt]);
  const ex = v.experiment;

  return (
    <div>
      <PageTitle eyebrow={v.name === "video_bay" ? "Second property · commercial site · real footage" : "Real footage · residential fly-over"} title={TITLES[v.name] || v.name}>
        {v.others.map((o) => (
          <button key={o} className="btn btn-ghost" onClick={() => onSwitch(o)}>{TITLES[o] || o}</button>
        ))}
      </PageTitle>
      <p className="-mt-2 mb-5 text-sm text-text-2">{v.summary?.one_sentence || "Tracked, described and checked against safety rules."}</p>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div>
          <div className="card relative overflow-hidden bg-black">
            {v.video ? (
              <>
                <video
                  ref={video}
                  src={mediaUrl(v.video) || undefined}
                  controls
                  muted
                  playsInline
                  className="block aspect-video w-full"
                  onTimeUpdate={(e) => setT(e.currentTarget.currentTime)}
                  onSeeked={(e) => setT(e.currentTarget.currentTime)}
                />
                <canvas ref={canvas} className="pointer-events-none absolute inset-x-0 top-0 aspect-video w-full" aria-hidden />
              </>
            ) : (
              <img src={mediaUrl(frame.img) || ""} alt={frame.description || frame.frame_id} className="block aspect-video w-full object-cover" />
            )}
          </div>
          {!v.video && (
            <input type="range" min={0} max={v.duration_s - 1 / v.fps} step={1 / v.fps} value={t}
              onChange={(e) => setT(Number(e.target.value))} className="mt-2 w-full" aria-label="Scrub the clip" />
          )}
          <div className="mono mt-2 flex flex-wrap justify-between gap-2 text-[11px] text-muted">
            <span>{frame.frame_id} · t={t.toFixed(1)}s · {hhmmss(frame.sec)}</span>
            <span>{frame.sent_to_vlm ? <span className="text-brand">described by the VLM</span> : `reused: ${frame.reason}`}</span>
          </div>
          <p className="mt-2 min-h-[2.5rem] text-sm">{said || "Not described yet."}</p>

          <div className="eyebrow mt-5">Frames the VLM saw ({described.length} of {v.frames.length})</div>
          <div className="mt-2 flex gap-1.5 overflow-x-auto pb-2 scroll-thin">
            {described.map((f) => (
              <button key={f.frame_id} onClick={() => seek(f.t)} title={f.description || f.frame_id}
                className={`shrink-0 overflow-hidden rounded-sm border ${f.frame_id === frame.frame_id ? "border-brand" : "border-line"}`}>
                <img src={mediaUrl(v.overlay ? f.img.replace(`/${v.name}/`, `/${v.name}/marked/`) : f.img) || ""} alt="" loading="lazy" className="h-14 w-24 object-cover" />
                <div className="mono bg-surface px-1 text-[10px] text-muted">{f.t.toFixed(1)}s</div>
              </button>
            ))}
          </div>
        </div>

        <aside className="space-y-4">
          {!!v.alerts?.length && (
            <section className="card p-4">
              <div className="flex items-center justify-between">
                <div className="eyebrow">Alerts</div>
                <span className="mono text-[10px] text-muted">{v.alerts.filter((a) => alertAt[a.alert_id] <= t).length} of {v.alerts.length} raised so far</span>
              </div>
              <ul className="mt-2 space-y-3">
                {v.alerts.map((a) => (
                  <li key={a.alert_id} className={alertAt[a.alert_id] <= t ? "" : "opacity-40"}>
                    <button className="text-left" onClick={() => seekFrame(a.evidence_frame_ids[0])}>
                      <SeverityBadge s={a.severity} /> <span className="text-sm">{a.message}</span>
                    </button>
                    <p className="mt-1 text-xs text-text-2">{a.recommendation}</p>
                    {alertAt[a.alert_id] > t && <p className="mono mt-0.5 text-[10px] text-muted">raised at {alertAt[a.alert_id].toFixed(1)}s, press play</p>}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!!v.logs?.length && (
            <section className="card p-4">
              <div className="eyebrow">Activity log</div>
              <ul className="mono mt-2 space-y-1 text-xs">
                {v.logs.map((l, i) => (
                  <li key={i}>
                    <button onClick={() => seekFrame(l.frame_id)}
                      className={`text-left hover:text-brand ${l.sec <= frame.sec ? "text-text" : "text-muted"}`}>{l.text}</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <Ask scenario={v.name} onFrame={seekFrame} />
        </aside>
      </div>

      {!!v.entities?.length && (
        <section className="mt-6">
          <div className="eyebrow">Tracked entities</div>
          <div className="mt-2 flex flex-wrap gap-2">
            {v.entities.map((e) => (
              <button key={e.entity_id} onClick={() => seekFrame(e.sightings[0])}
                className={`mono rounded-sm border px-2 py-1 text-xs ${frame.entity_ids?.includes(e.entity_id) ? "border-brand text-brand" : "border-line text-text-2"}`}>
                {e.entity_id} {e.name}
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Frames sampled" value={`${v.stats.extracted} @ ${v.fps} fps`} />
        <Kpi label="Sent to VLM" value={v.stats.sent_to_vlm} hint={v.stats.vlm_model} />
        <Kpi label="Calls saved" value={`${v.stats.calls_saved_pct}%`} hint="Frames answered without calling the vision model" />
        {ex ? <Kpi label="Tracks" value={ex.tracks} hint={`${ex.tracks_rejected_by_vlm.length} groups rejected by the VLM as not a person or vehicle`} />
          : <Kpi label="Duration" value={`${v.duration_s}s`} />}
      </section>

      {ex && (
        <section className="card mt-6 overflow-x-auto p-4">
          <div className="eyebrow">Measured on this clip</div>
          <table className="mono mt-3 w-full text-xs">
            <thead className="text-muted">
              <tr><th className="py-1 text-left font-normal">What</th><th className="text-right font-normal">Before</th><th className="text-right font-normal">After</th></tr>
            </thead>
            <tbody>
              <tr className="border-t border-line"><td className="py-1.5">Frames sent to the VLM (cascade: raw counts + CLIP → tracks)</td>
                <td className="text-right">{ex.cascade.old_sent} of {ex.cascade.frames}</td><td className="text-right">{ex.cascade.track_sent} of {ex.cascade.frames}</td></tr>
              <tr className="border-t border-line"><td className="py-1.5">Distinct frame texts (prompt v2 whole scene → v3 changes only)</td>
                <td className="text-right">{pct(ex.v2.distinct_ratio)}</td><td className="text-right">{pct(ex.v3.distinct_ratio)}</td></tr>
              <tr className="border-t border-line"><td className="py-1.5">VLM agrees with DETR that a person is present (v2 → v3)</td>
                <td className="text-right">{pct(ex.v2.agreement_with_detr.person)}</td><td className="text-right">{pct(ex.v3.agreement_with_detr.person)}</td></tr>
            </tbody>
          </table>
          <p className="mt-2 text-[11px] text-muted">v3 sees the tracker&apos;s numbered boxes, so part of its agreement with DETR comes from that. {ex.v3.no_change_frames} frames were &quot;No change.&quot;</p>
        </section>
      )}

      <p className="mono mt-6 text-[11px] text-muted">Source: {v.source}</p>
      <div className="fixed right-4 bottom-4 z-40 w-80 space-y-2" aria-live="assertive">
        {toasts.map((id) => {
          const a = v.alerts?.find((x) => x.alert_id === id);
          return a ? (
            <div key={id} className={`toast card border-l-4 p-3 shadow-xl ${a.severity === "WARNING" ? "border-l-warn" : "border-l-critical"}`}>
              <SeverityBadge s={a.severity} />
              <p className="mt-2 text-sm">{a.message}</p>
              <p className="mt-1 text-xs text-muted">→ {a.recommendation}</p>
            </div>
          ) : null;
        })}
      </div>
    </div>
  );
}

function Ask({ scenario, onFrame }: { scenario: string; onFrame: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [a, setA] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function go(question: string) {
    if (!question.trim() || busy) return;
    setBusy(true);
    setA(null);
    try {
      const r = await live<{ answer: string }>("/api/ask", { scenario, question, history: [] });
      setA(r.answer);
    } catch {
      setA("The agent is not reachable right now. The log and alerts above come from the same run.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card p-4">
      <div className="eyebrow">Ask about this clip</div>
      <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); go(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={scenario === "video_bay" ? "What was the forklift doing?" : "Ask about this clip"}
          className="min-w-0 flex-1 rounded-sm border border-line bg-surface-2 px-2 py-1.5 text-sm" aria-label="Question about this clip" />
        <button className="btn" disabled={busy}>{busy ? "…" : "Ask"}</button>
      </form>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {["What objects were in the video?", "Any safety issues?"].map((s) => (
          <button key={s} className="mono rounded-sm border border-line px-1.5 py-0.5 text-[11px] text-text-2 hover:border-brand" onClick={() => go(s)}>{s}</button>
        ))}
      </div>
      {a && <div className="mt-3 text-sm"><Markdown text={a} onFrame={onFrame} /></div>}
    </section>
  );
}
