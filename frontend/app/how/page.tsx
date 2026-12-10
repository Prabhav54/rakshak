import Link from "next/link";

const PIPELINE = [
  ["Telemetry + frames", "Scripted dock missions (5 s per frame) or real video at 1 fps"],
  ["Perception", "Gemini Flash-Lite turns text into structured objects; a regex parser is the fallback. Real video goes through a VLM."],
  ["Telemetry fusion", "Altitude, heading and gimbal pitch project the camera onto the site plan to get the zone. Flight flags: battery, wind, GPS, geofence."],
  ["Entity memory", "Objects are matched to remembered entities by colour, make, model, clothing and plate. Stable IDs like V-001."],
  ["Events", "Entry, exit, dwell, object left or removed, gate state change, hazards, flight edges."],
  ["Brain 1: rules", "YAML rules, drafted by Gemini and reviewed by hand. Fast, auditable, cooldowns, logged suppressions."],
  ["Brain 2: reasoner", "At the end of each patrol, a stronger Gemini model reads the compact memory and adds pattern alerts (theft, casing). It must cite real frames."],
  ["Actions", "Alerts trigger verification hovers and rescans. Those new frames flow back through the same pipeline (closed loop)."],
];

const SCALE = [
  ["Context across a whole day", "Memory is hierarchical: frames, 5-minute windows, mission summaries, a daily digest. The reasoner sees entity timelines (a few KB), not thousands of frames, so its prompt grows with the number of things on site, not with hours of video."],
  ["Cost per frame", "Rules, fusion and memory run without an LLM, in a few ms per frame on a laptop CPU. Text perception is batched and deduplicated. For real video, a pixel/DETR/CLIP cascade decides which frames are worth a vision call."],
  ["Many sites, many docks", "Each site is one event stream with its own memory, which shards cleanly by site. SQLite and an in-memory vector search would become Postgres plus pgvector or LanceDB. Frames would go to object storage, with a queue between perception and the rest."],
  ["Free-tier reality", "Every model call goes through one adapter with a fallback chain, retries and a disk cache. The public demo replays precomputed outputs and caps live calls per IP and per day, so it never runs out mid-review."],
];

export default function HowPage() {
  return (
    <div className="max-w-5xl">
      <div className="eyebrow">How it works</div>
      <h1 className="mt-2 text-3xl font-medium tracking-tight">
        Event-sourced memory, <span className="font-serif italic text-brand">two brains</span>, one closed loop
      </h1>
      <p className="mt-3 max-w-3xl text-text-2">
        Every layer is stored, indexed and visible in this dashboard. The LLM is used where judgement helps (reading descriptions,
        spotting patterns, answering questions, writing rules). Plain code is used where it must be exact (geometry, timing,
        thresholds).
      </p>

      <ol className="mt-8 grid gap-3 md:grid-cols-2">
        {PIPELINE.map(([t, d], i) => (
          <li key={t} className="card flex gap-4 p-4">
            <span className="mono text-2xl text-brand">{String(i + 1).padStart(2, "0")}</span>
            <div>
              <div className="font-medium">{t}</div>
              <p className="mt-1 text-sm text-text-2">{d}</p>
            </div>
          </li>
        ))}
      </ol>

      <div className="card mt-6 p-4">
        <div className="eyebrow">Then, on top of the stored memory</div>
        <ul className="mt-3 grid gap-3 text-sm text-text-2 md:grid-cols-3">
          <li>
            <Link href="/frames" className="text-text hover:text-brand">Frame index</Link>: SQLite FTS5 for keywords and Gemini embeddings for meaning, over scripted and real-video frames alike.
          </li>
          <li>
            <Link href="/agent" className="text-text hover:text-brand">Analyst agent</Link>: a plain Gemini function-calling loop over 9 tools. Citations are checked against the index.
          </li>
          <li>
            <Link href="/rules" className="text-text hover:text-brand">Rule compiler</Link>: plain English to a validated YAML rule, shown as a diff, then backtested on stored history.
          </li>
        </ul>
      </div>

      <h2 id="scale" className="mt-12 text-2xl font-medium">
        How it <span className="font-serif italic text-brand">scales</span>
      </h2>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {SCALE.map(([t, d]) => (
          <div key={t} className="card p-4">
            <div className="font-medium">{t}</div>
            <p className="mt-1 text-sm text-text-2">{d}</p>
          </div>
        ))}
      </div>

      <h2 className="mt-12 text-2xl font-medium">Which model does which job</h2>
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
            ["Pattern reasoner and daily digest", "gemini-3.8-flash, then 3.6 / 3.5 flash", "offline, once per patrol"],
            ["Real video frames and summary", "Flash-Lite VLM (6 images per call), Flash summary", "offline"],
            ["Rule drafting (AI-generated component)", "gemini-3.6-flash", "once, reviewed by hand"],
            ["Agent Q&A and rule compiler", "gemini-3.1-flash-lite, then 3.5-flash-lite", "live, rate-limited and cached"],
            ["Meaning search", "gemini-embedding-001 (768-d)", "228 texts embedded once; 1 call per search"],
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
