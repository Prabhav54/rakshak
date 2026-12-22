"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

interface DayScale {
  frames: number; distinct_descriptions: number; perception_calls: number; reasoner_calls: number;
  reasoner_prompt_chars: number[]; entities: number; ms_per_frame_without_llm: number | null;
}

const STEPS: [string, string][] = [
  ["Frames + telemetry", "text or video"],
  ["Perception", "Flash-Lite / VLM"],
  ["Fusion", "zone from pose"],
  ["Entity memory", "stable IDs"],
  ["Events", "enter, dwell, left"],
];

function Diagram() {
  const w = 118, gap = 18, y = 40, h = 54;
  const x = (i: number) => 10 + i * (w + gap);
  return (
    <svg viewBox="0 0 980 300" className="w-full" role="img" aria-label="Pipeline: frames and telemetry, perception, fusion, entity memory, events, then rules and the LLM reasoner, then alerts and actions, which send verification flights back as new frames. Everything is stored in an index used by the agent and the rule compiler.">
      <defs>
        <marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0,0 L8,4 L0,8 z" fill="#999" />
        </marker>
      </defs>
      {STEPS.map(([t, d], i) => (
        <g key={t}>
          <rect x={x(i)} y={y} width={w} height={h} rx="4" fill="#242424" stroke="#3d3d3d" />
          <text x={x(i) + w / 2} y={y + 23} textAnchor="middle" fill="#f0f0f0" fontSize="13">{t}</text>
          <text x={x(i) + w / 2} y={y + 41} textAnchor="middle" fill="#999" fontSize="11" fontFamily="monospace">{d}</text>
          {i < STEPS.length - 1 && <line x1={x(i) + w} y1={y + h / 2} x2={x(i + 1) - 2} y2={y + h / 2} stroke="#999" markerEnd="url(#arr)" />}
        </g>
      ))}
      {/* two brains */}
      {[["Brain 1: rules", "YAML, auditable", 8], ["Brain 2: reasoner", "Flash, cites frames", 70]].map(([t, d, dy]) => (
        <g key={t as string}>
          <rect x={x(5)} y={(dy as number) - 2} width={w} height={h} rx="4" fill="#2e2e2e" stroke="#d95b28" />
          <text x={x(5) + w / 2} y={(dy as number) + 21} textAnchor="middle" fill="#f0f0f0" fontSize="13">{t}</text>
          <text x={x(5) + w / 2} y={(dy as number) + 39} textAnchor="middle" fill="#999" fontSize="11" fontFamily="monospace">{d}</text>
          <line x1={x(4) + w} y1={y + h / 2} x2={x(5) - 2} y2={(dy as number) + 25} stroke="#999" markerEnd="url(#arr)" />
          <line x1={x(5) + w} y1={(dy as number) + 25} x2={x(6) - 2} y2={y + h / 2} stroke="#999" markerEnd="url(#arr)" />
        </g>
      ))}
      <rect x={x(6)} y={y} width={w - 30} height={h} rx="4" fill="#242424" stroke="#ef4444" />
      <text x={x(6) + (w - 30) / 2} y={y + 23} textAnchor="middle" fill="#f0f0f0" fontSize="13">Alerts</text>
      <text x={x(6) + (w - 30) / 2} y={y + 41} textAnchor="middle" fill="#999" fontSize="11" fontFamily="monospace">+ actions</text>
      {/* closed loop */}
      <path d={`M ${x(6) + (w - 30) / 2} ${y + h} V 160 H ${x(0) + w / 2} V ${y + h + 4}`} fill="none" stroke="#d95b28" strokeDasharray="5 4" markerEnd="url(#arr)" />
      <text x={(x(0) + x(6)) / 2 + 60} y="154" textAnchor="middle" fill="#d95b28" fontSize="11" fontFamily="monospace">verification flight / re-scan → new frames (closed loop)</text>
      {/* storage and consumers */}
      <rect x={x(0)} y="196" width={x(6) + w - 30 - x(0)} height="36" rx="4" fill="#1f1f1f" stroke="#3d3d3d" />
      <text x={(x(0) + x(6) + w - 30) / 2} y="219" textAnchor="middle" fill="#d6d6d6" fontSize="12">every layer stored: frames · observations · entities · events · alerts · summaries (SQLite FTS5 + embeddings)</text>
      {[["Frame index", 1], ["Analyst agent", 3], ["Rule compiler", 5]].map(([t, i]) => (
        <g key={t as string}>
          <line x1={x(i as number) + w / 2} y1="232" x2={x(i as number) + w / 2} y2="254" stroke="#999" markerEnd="url(#arr)" />
          <rect x={x(i as number)} y="256" width={w} height="32" rx="4" fill="#242424" stroke="#1193d4" />
          <text x={x(i as number) + w / 2} y="277" textAnchor="middle" fill="#f0f0f0" fontSize="12">{t}</text>
        </g>
      ))}
    </svg>
  );
}

function Scale() {
  const [days, setDays] = useState<Record<string, DayScale> | null>(null);
  const [sites, setSites] = useState(50);
  useEffect(() => {
    fetch("/snapshot/scale.json").then((r) => (r.ok ? r.json() : null)).then(setDays).catch(() => {});
  }, []);
  const d = days?.day1;
  const v = days?.video as unknown as VideoScaleData | undefined;
  if (!d) return null;
  const llmPerSite = d.perception_calls + d.reasoner_calls + 1;
  const cpuS = (sites * d.frames * (d.ms_per_frame_without_llm || 0)) / 1000;
  const prompt = d.reasoner_prompt_chars;
  const fmt = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 1 });
  return (
    <section className="card mt-4 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="eyebrow">Scripted day1 (text frames), multiplied out</div>
        <label className="mono flex items-center gap-2 text-xs">
          sites <input type="range" min={1} max={500} value={sites} onChange={(e) => setSites(Number(e.target.value))} aria-label="Number of sites" />
          <span className="w-10 text-right text-brand">{sites}</span>
        </label>
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Num label="Frames / day" value={fmt(sites * d.frames)} note={`${fmt(d.frames)} per site (10 patrols)`} />
        <Num label="LLM calls / day" value={fmt(sites * llmPerSite)} note={`${llmPerSite} per site: ${d.perception_calls} perception (${d.distinct_descriptions} distinct texts), ${d.reasoner_calls} reasoner, 1 digest`} />
        <Num label="CPU for rules + memory" value={`${fmt(cpuS)} s`} note={`${d.ms_per_frame_without_llm} ms per frame, no LLM`} />
        <Num label="Reasoner prompt at day end" value={`${fmt(prompt[prompt.length - 1] / 1000)} KB`} note={`grows with activity, not hours: ${fmt(prompt[0] / 1000)} KB → ${fmt(prompt[prompt.length - 1] / 1000)} KB over ${prompt.length} patrols; per site, independent of site count`} />
      </div>
      <p className="mt-3 text-xs text-muted">
        Perception calls drop because identical descriptions are cached: {fmt(d.frames)} frames had {d.distinct_descriptions} distinct texts. Projection = measured
        per-site numbers × sites; it ignores queueing and assumes sites look like day1.
      </p>
      {v && <VideoScale v={v} sites={sites} reasoner={d.reasoner_calls} fmt={fmt} />}
    </section>
  );
}

interface VideoScaleData { clip_frames: number; clip_fps: number; cascade_sent: number; images_per_call: number; airborne_s: number; sample_fps: number }

// Real video, not scripted text: every frame is new, so nothing is saved by caching identical descriptions.
function VideoScale({ v, sites, reasoner, fmt }: { v: VideoScaleData; sites: number; reasoner: number; fmt: (n: number) => string }) {
  const frames = v.airborne_s * v.sample_fps;
  const rate = v.cascade_sent / v.clip_frames;
  const vlmCalls = Math.ceil((frames * rate) / v.images_per_call);
  const perSite = vlmCalls + reasoner + 1;
  return (
    <div className="mt-5 border-t border-line pt-4">
      <div className="eyebrow">Same day as real video, from the warehouse clip</div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Num label="Frames / day" value={fmt(sites * frames)} note={`${fmt(frames)} per site: ${fmt(v.airborne_s / 3600)} h airborne at ${v.sample_fps} fps`} />
        <Num label="Sent to the VLM" value={`${Math.round(rate * 100)}%`} note={`cascade measured on the clip: ${v.cascade_sent} of ${v.clip_frames} frames (filmed at ${v.clip_fps} fps)`} />
        <Num label="VLM calls / day" value={fmt(sites * vlmCalls)} note={`${fmt(vlmCalls)} per site at ${v.images_per_call} images per call`} />
        <Num label="All LLM calls / day" value={fmt(sites * perSite)} note={`${fmt(perSite)} per site: VLM + ${reasoner} reasoner + 1 digest`} />
      </div>
      <p className="mt-3 text-xs text-muted">
        The send rate was measured at {v.clip_fps} fps, where neighbouring frames are near copies; at {v.sample_fps} fps more frames will differ, so treat this as a lower bound.
        This is the number that decides cost at scale, and it is why the cascade (cheap detector first, VLM only on change) matters.
      </p>
    </div>
  );
}

function Num({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="rounded border border-line p-3">
      <div className="mono text-[10px] tracking-wider text-muted uppercase">{label}</div>
      <div className="mono mt-1 text-2xl">{value}</div>
      <div className="mt-1 text-[11px] text-text-2">{note}</div>
    </div>
  );
}

const SCALE_NOTES = [
  ["Many sites", "Each site is its own event stream and memory, so it shards by site. SQLite and in-memory vector search become Postgres + pgvector; frames go to object storage with a queue before perception."],
  ["Free tier", "All model calls go through one adapter with fallbacks, retries and a disk cache. The public demo replays precomputed outputs and caps live calls per IP and per day."],
];

export default function HowPage() {
  return (
    <div className="max-w-6xl">
      <h1 className="text-3xl font-medium tracking-tight">How it works</h1>
      <p className="mt-1 text-text-2">LLMs where judgement helps; plain code where it must be exact (geometry, timing, thresholds).</p>
      <div className="card mt-5 p-4"><Diagram /></div>
      <p className="mt-2 text-xs text-muted">
        Open each layer: <Link href="/frames" className="hover:text-brand">frame index</Link> · <Link href="/entities" className="hover:text-brand">entities</Link> ·{" "}
        <Link href="/alerts" className="hover:text-brand">alerts</Link> · <Link href="/agent" className="hover:text-brand">agent</Link> · <Link href="/rules" className="hover:text-brand">rules</Link>
      </p>

      <h2 id="scale" className="mt-10 text-2xl font-medium">Scale</h2>
      <Scale />
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {SCALE_NOTES.map(([t, d]) => (
          <div key={t} className="card p-4">
            <div className="font-medium">{t}</div>
            <p className="mt-1 text-sm text-text-2">{d}</p>
          </div>
        ))}
      </div>

      <h2 className="mt-10 text-2xl font-medium">Which model does which job</h2>
      <table className="mt-4 w-full text-sm">
        <thead className="mono text-left text-[11px] tracking-wider text-muted uppercase">
          <tr className="border-b border-line">
            <th className="py-2">Job</th>
            <th>Model</th>
            <th>When</th>
          </tr>
        </thead>
        <tbody className="text-text-2">
          {[
            ["Text perception", "gemini-3.1-flash-lite, then regex", "offline, batched 25 per call"],
            ["Pattern reasoner and daily digest", "shipped days: gemini-3.5-flash-lite (Flash chain 3.8 / 3.6 / 3.5 in earlier runs, see Evaluation)", "during the run: on high-signal events (parcel picked up, repeat street pass, fence probing, tailgating) and once at the end of each patrol"],
            ["Real video frames and summary", "Flash-Lite VLM (6 images per call), Flash summary", "offline"],
            ["Uploaded video (Analyse your video)", "gemini-3.5-flash-lite, then 3.1-flash-lite and 3.5-flash", "live: keyframes in batches of 2 to 6 while the clip plays, each with memory of the earlier batches"],
            ["Rule drafting (AI-generated component)", "gemini-3.6-flash", "once, reviewed by hand"],
            ["Agent Q&A and rule compiler", "gemini-3.1-flash-lite, then 3.5-flash-lite", "live, rate-limited and cached"],
            ["Meaning search", "gemini-embedding-001 (768-d)", "349 texts embedded once; 1 call per search"],
            ["Real-video detection, tracking, cascade", "DETR and CLIP via Hugging Face Transformers (run locally)", "offline, no API quota"],
          ].map((r) => (
            <tr key={r[0]} className="border-b border-line/60">
              <td className="py-2 text-text">{r[0]}</td>
              <td className="mono text-xs">{r[1]}</td>
              <td>{r[2]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
