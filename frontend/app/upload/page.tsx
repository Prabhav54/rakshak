"use client";

import { useEffect, useRef, useState } from "react";
import { PageTitle, SeverityBadge, SourceBadge } from "@/components/ui";
import { live } from "@/lib/api";
import { extractKeyframes, type Keyframe } from "@/lib/keyframes";
import type { Severity } from "@/lib/types";

interface Obj { ref: string; kind: string; label: string; details: string; action: string; area: string; box_2d: number[] }
interface Frame { index: number; t: number; time: string; caption: string; visibility: string; objects: Obj[] }
interface ClipAlert {
  id: string; type: string; severity: Severity; message: string; recommendation: string; reasoning: string;
  source: "rule" | "model" | "rule+model"; frames: number[]; frame: number; t: number; time: string; confidence: number;
}
interface Analysis {
  summary: string; setting: string; level: Severity | "CLEAR"; alerts: ClipAlert[];
  entities: { ref: string; kind: string; name: string; first: number; last: number; seconds: number; areas: string[] }[];
  logs: { frame: number; time: string; text: string }[];
  frames: Frame[]; dropped: string[]; frames_missed: number;
  meta: { model: string; latency_ms: number; cached: boolean; keyframes: number; duration: number; start_time: string };
  saved?: boolean;
}

interface Sample { id: string; label: string; time: string; credit: string }
const COLORS: Record<string, string> = { person: "#f2c202", vehicle: "#d95b28", animal: "#1193d4", object: "#a3a3a3", hazard: "#ef4444" };
const QUESTIONS = ["Should I worry about anything?", "What objects were in the video?", "How many people appeared?"];
const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

export default function UploadPage() {
  const [url, setUrl] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [start, setStart] = useState("23:30");
  const [place, setPlace] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [frames, setFrames] = useState<Keyframe[]>([]);
  const [res, setRes] = useState<Analysis | null>(null);
  const [now, setNow] = useState(0);
  const [dragging, setDragging] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const run = useRef(0); // a newer upload makes older replies stale
  const [samples, setSamples] = useState<Sample[]>([]);
  const [sample, setSample] = useState<Sample | null>(null);

  useEffect(() => {
    fetch("/samples/clips/samples.json").then((r) => r.json()).then(setSamples).catch(() => {});
  }, []);

  useEffect(() => () => { if (url?.startsWith("blob:")) URL.revokeObjectURL(url); }, [url]);

  function choose(src: string, label: string, s: Sample | null = null) {
    run.current++;
    setSample(s);
    setUrl(src);
    setName(label);
    setFrames([]);
    setRes(null);
    setErr(null);
    setStatus(null);
    setNow(0);
  }

  function takeFile(f: File | undefined) {
    if (!f) return;
    if (!f.type.startsWith("video/")) { setErr("That is not a video file. Use MP4 or WebM."); return; }
    choose(URL.createObjectURL(f), f.name);
  }

  async function analyse() {
    if (!url) return;
    const me = ++run.current;
    setErr(null);
    setRes(null);
    try {
      let kf = frames;
      let duration = video.current?.duration || 0;
      if (!kf.length) {
        setStatus("Reading the video in your browser…");
        const out = await extractKeyframes(url, (d, t) => me === run.current && setStatus(`Looking for changes: ${d} of ${t}`));
        kf = out.frames;
        duration = out.duration;
        if (me !== run.current) return;
        setFrames(kf);
      }
      const body = { start_time: start, place, duration: Number.isFinite(duration) ? duration : kf[kf.length - 1].t,
        frames: kf.map((f) => ({ t: f.t, image_b64: f.image })) };
      for (let attempt = 1; ; attempt++) {
        setStatus(`Analysing ${kf.length} keyframes (usually 10 to 60 s)…`);
        try {
          const r = await live<Analysis>("/api/clip/analyse", body, 125000);
          if (me !== run.current) return;
          setRes(r);
          break;
        } catch (e) {
          if (me !== run.current) return;
          // The free model tier is often briefly overloaded; waiting a little usually works.
          const busy = e instanceof Error && /busy|did not answer|budget|asked a lot/.test(e.message);
          if (attempt >= 3 || !busy) {
            // A sample has a result saved from an earlier run: show it, clearly marked, rather than nothing.
            if (sample) {
              const saved = await fetch(`/samples/clips/${sample.id}.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
              if (saved && me === run.current) {
                setRes({ ...saved, saved: true });
                setStatus(null);
                return;
              }
            }
            throw e;
          }
          setStatus(`The vision models are busy. Trying again (${attempt + 1} of 3)…`);
          await sleep(12000);
        }
      }
    } catch (e) {
      if (me === run.current) setErr(e instanceof Error ? e.message : String(e));
    }
    if (me === run.current) setStatus(null);
  }

  function seek(index: number) {
    const f = res?.frames.find((x) => x.index === index);
    if (!f || !video.current) return;
    video.current.pause();
    video.current.currentTime = f.t;
    setNow(f.t);
    video.current.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  const shown = res?.frames.reduce<Frame | null>((best, f) => (Math.abs(f.t - now) < Math.abs((best?.t ?? 1e9) - now) ? f : best), null);
  const boxes = shown && Math.abs(shown.t - now) < 0.8 ? shown.objects.filter((o) => o.box_2d.length === 4) : [];

  return (
    <div>
      <PageTitle eyebrow="Live · any video, any scene" title="Analyse your video" />
      <p className="-mt-2 mb-5 max-w-3xl text-sm text-text-2">
        Drop in a clip. Your browser picks the keyframes where something changed, the vision model reads them together, and fixed
        rules plus the model raise alerts. The video itself never leaves your computer.
      </p>

      <section className="card p-4">
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); takeFile(e.dataTransfer.files[0]); }}
          className={`flex flex-wrap items-center gap-3 rounded-sm border border-dashed p-4 ${dragging ? "border-brand bg-brand-tint" : "border-line"}`}
        >
          <label className="btn cursor-pointer">
            Choose video
            <input type="file" accept="video/*" className="sr-only" onChange={(e) => { takeFile(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <span className="text-sm text-muted">or drop it here · MP4 or WebM</span>
        </div>
        {!!samples.length && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="mono mr-1 text-[11px] text-muted">or try a sample:</span>
            {samples.map((x) => (
              <button key={x.id} onClick={() => { setStart(x.time); choose(`/samples/clips/${x.id}.mp4`, `${x.label} · ${x.credit}`, x); }}
                aria-pressed={sample?.id === x.id}
                className={`mono rounded-sm border px-2 py-1 text-[11px] ${sample?.id === x.id ? "border-brand text-brand" : "border-line text-text-2 hover:border-brand"}`}>
                {x.label} · {x.time}
              </button>
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="mono text-[11px] text-muted">
            Filmed at
            <input type="time" value={start} required onChange={(e) => setStart(e.target.value || "23:30")} className="input mt-1 block" />
          </label>
          <div className="flex gap-1.5">
            {[["Night", "23:30"], ["Day", "14:00"]].map(([label, t]) => (
              <button key={t} onClick={() => setStart(t)} aria-pressed={start === t}
                className={`mono rounded-sm border px-2 py-1.5 text-[11px] ${start === t ? "border-brand text-brand" : "border-line text-muted"}`}>{label}</button>
            ))}
          </div>
          <label className="mono min-w-56 flex-1 text-[11px] text-muted">
            Where is it? (optional)
            <input value={place} maxLength={80} placeholder="back gate of a house" onChange={(e) => setPlace(e.target.value)} className="input mt-1 block w-full" />
          </label>
          <button className="btn" disabled={!url || !!status} onClick={analyse}>{status ? "Working…" : "Analyse"}</button>
        </div>
        <p className="mono mt-2 text-[11px] text-muted">Time of day matters: a stranger at 23:30 is an alert, at 14:00 usually not.</p>
        {status && <p className="mono mt-2 text-xs text-brand" role="status">{status}</p>}
        {err && <p className="mt-2 text-sm text-warn" role="alert">{err}</p>}
      </section>

      {url && (
        <div className="mt-4 grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <section className="card self-start p-3">
            <div className="mono mb-2 truncate text-[11px] text-muted">{name}</div>
            <div className="relative mx-auto w-fit max-w-full">
              <video ref={video} src={url} controls muted playsInline preload="auto" className="block max-h-[55vh] max-w-full"
                onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)} onSeeked={(e) => setNow(e.currentTarget.currentTime)} />
              <div className="pointer-events-none absolute inset-0">
                {boxes.map((o, i) => {
                  const [y1, x1, y2, x2] = o.box_2d;
                  return (
                    <div key={o.ref + i} className="absolute border-2"
                      style={{ left: `${x1 / 10}%`, top: `${y1 / 10}%`, width: `${(x2 - x1) / 10}%`, height: `${(y2 - y1) / 10}%`, borderColor: COLORS[o.kind] }}>
                      <span className="mono absolute -top-4 left-0 bg-black/75 px-1 text-[10px] whitespace-nowrap" style={{ color: COLORS[o.kind] }}>{o.ref} {o.label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
            {shown && <p className="mt-2 text-sm"><span className="mono mr-2 text-[11px] text-muted">{shown.time}</span>{shown.caption}</p>}
            {res && (
              <div className="relative mt-2 h-6 rounded-sm border border-line bg-bg" aria-label="Alerts over the clip">
                {res.alerts.map((a) => (
                  <button key={a.id} title={`${a.time} ${a.message}`} aria-label={`Go to ${a.severity} alert: ${a.message}`} onClick={() => seek(a.frame)}
                    className="absolute top-0 h-full w-1.5 -translate-x-1/2"
                    style={{ left: `${(100 * a.t) / (res.meta.duration || 1)}%`, background: a.severity === "WARNING" ? "#f2c202" : a.severity === "INFO" ? "#1193d4" : "#ef4444" }} />
                ))}
                <div className="pointer-events-none absolute top-0 h-full w-0.5 bg-text" style={{ left: `${Math.min(100, (100 * now) / (res.meta.duration || 1))}%` }} />
              </div>
            )}
            {!!frames.length && (
              <div className="mt-3">
                <div className="eyebrow">Keyframes sent ({frames.length})</div>
                <div className="scroll-thin mt-2 flex gap-1.5 overflow-x-auto pb-1">
                  {frames.map((f, i) => (
                    <button key={i} onClick={() => seek(i)} className="shrink-0 rounded-sm border border-line hover:border-brand" aria-label={`Keyframe at ${f.t} seconds`}>
                      <img src={f.image} alt="" className="h-14 w-24 object-cover" />
                      <span className="mono block text-[10px] text-muted">{f.t.toFixed(1)}s</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>

          <div className="space-y-4" aria-live="polite">
            {!res ? (
              <div className="card p-6 text-sm text-muted">{status ? "Results appear here." : "Press Analyse to see alerts, a log, tracked things and a searchable frame index."}</div>
            ) : (
              <>
                <section className="card p-4">
                  <div className="flex items-center gap-2">
                    {res.level === "CLEAR"
                      ? <span className="mono rounded-sm border border-ok/50 bg-ok/10 px-1.5 py-0.5 text-[11px] text-ok">✓ ALL CLEAR</span>
                      : <SeverityBadge s={res.level} />}
                    <span className="eyebrow">{res.setting.replace("_", " ")}</span>
                  </div>
                  <p className="mt-2 leading-snug">{res.summary}</p>
                  {res.saved && <p className="mt-2 text-xs text-warn">The live model was busy, so this is the saved result from an earlier run of the same pipeline on this sample.</p>}
                  <p className="mono mt-2 text-[11px] text-muted">
                    {res.meta.keyframes} keyframes · {res.meta.duration}s clip · {res.meta.model}{res.meta.cached ? " · cached" : ` · ${(res.meta.latency_ms / 1000).toFixed(1)}s`}
                    {res.frames_missed > 0 && ` · ${res.frames_missed} frames not described`}
                  </p>
                </section>

                <section className="card p-4">
                  <div className="eyebrow">Alerts ({res.alerts.length})</div>
                  {!res.alerts.length && <p className="mt-2 text-sm text-muted">No rule matched and the model found no incident.</p>}
                  <ul className="mt-2 space-y-2">
                    {res.alerts.map((a) => (
                      <li key={a.id} className="rounded-sm border border-line p-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <SeverityBadge s={a.severity} />
                          {a.source !== "model" && <SourceBadge source="rule" />}
                          {a.source !== "rule" && <span className="mono rounded-sm border border-brand/60 bg-brand-tint px-1.5 py-0.5 text-[11px] text-brand">MODEL {Math.round(a.confidence * 100)}%</span>}
                          <button onClick={() => seek(a.frame)} className="mono ml-auto text-[11px] text-muted hover:text-brand">{a.time} ▶</button>
                        </div>
                        <p className="mt-1.5 text-sm">{a.message}</p>
                        <p className="mt-1 text-sm text-text-2"><span className="mono mr-2 text-[10px] tracking-wider text-muted uppercase">Recommended</span>{a.recommendation}</p>
                        {a.reasoning && <p className="mt-1 text-xs text-muted">{a.reasoning}</p>}
                      </li>
                    ))}
                  </ul>
                  {!!res.dropped.length && (
                    <details className="mono mt-2 text-[11px] text-muted"><summary>{res.dropped.length} model claim(s) not published</summary>
                      {res.dropped.map((d) => <p key={d} className="mt-1">{d}</p>)}
                    </details>
                  )}
                </section>
                <Ask key={res.meta.model + res.summary} res={res} seek={seek} />
              </>
            )}
          </div>
        </div>
      )}

      {res && <Details res={res} seek={seek} />}
    </div>
  );
}

function Ask({ res, seek }: { res: Analysis; seek: (i: number) => void }) {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<{ q: string; a: string; frames: number[] }[]>([]);
  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setBusy(true);
    try {
      const r = await live<{ answer: string; frames: number[] }>("/api/clip/ask", { analysis: res, question });
      setLog((l) => [...l, { q: question, a: r.answer, frames: r.frames }]);
      setQ("");
    } catch (e) {
      setLog((l) => [...l, { q: question, a: e instanceof Error ? e.message : String(e), frames: [] }]);
    }
    setBusy(false);
  }
  return (
    <section className="card p-4">
      <div className="eyebrow">Ask about this video</div>
      {log.map((m, i) => (
        <div key={i} className="mt-2 text-sm">
          <p className="text-brand">{m.q}</p>
          <p className="whitespace-pre-wrap">{m.a}</p>
          {m.frames.slice(0, 6).map((f) => <button key={f} onClick={() => seek(f)} className="mono mr-1 rounded-sm border border-line px-1.5 text-[11px] text-muted hover:text-brand">frame {f}</button>)}
        </div>
      ))}
      <div className="mt-2 flex flex-wrap gap-1.5">
        {QUESTIONS.map((s) => <button key={s} disabled={busy} onClick={() => ask(s)} className="mono rounded-sm border border-line px-2 py-1 text-[11px] text-text-2 hover:border-brand">{s}</button>)}
      </div>
      <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} className="input min-w-0 flex-1" placeholder="when did the truck first appear?" aria-label="Question about this video" />
        <button className="btn" disabled={busy || !q.trim()}>{busy ? "…" : "Ask"}</button>
      </form>
    </section>
  );
}

function Details({ res, seek }: { res: Analysis; seek: (i: number) => void }) {
  const [q, setQ] = useState("");
  const words = q.toLowerCase().split(/\s+/).filter((w) => w && !["show", "all", "events", "frames", "me", "the"].includes(w));
  const hits = res.frames.filter((f) => {
    const text = `${f.time} ${f.caption} ${f.objects.map((o) => `${o.ref} ${o.kind} ${o.label} ${o.details} ${o.action} ${o.area}`).join(" ")}`.toLowerCase();
    return words.every((w) => text.includes(w.replace(/s$/, "")));
  });
  function download() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(res, null, 2)], { type: "application/json" }));
    a.download = "rakshak-analysis.json";
    a.click();
    URL.revokeObjectURL(a.href);
  }
  return (
    <div className="mt-4 space-y-4">
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
        <section className="card p-4">
          <div className="eyebrow">Activity log</div>
          <ul className="mono scroll-thin mt-2 max-h-64 space-y-1 overflow-y-auto text-xs text-text-2">
            {res.logs.map((l, i) => <li key={i}><button className="text-left hover:text-brand" onClick={() => seek(l.frame)}>{l.text}</button></li>)}
            {!res.logs.length && <li className="text-muted">Nothing to log.</li>}
          </ul>
        </section>
        <section className="card p-4">
          <div className="eyebrow">Tracked across the clip ({res.entities.length})</div>
          <ul className="scroll-thin mt-2 max-h-64 space-y-1 overflow-y-auto text-sm">
            {res.entities.map((e) => (
              <li key={e.ref}>
                <button className="text-left hover:text-brand" onClick={() => seek(e.first)}>
                  <span className="mono mr-2" style={{ color: COLORS[e.kind] }}>{e.ref}</span>{e.name}
                  <span className="mono ml-2 text-[11px] text-muted">{e.areas.join(" → ").replace(/_/g, " ")} · {e.seconds}s</span>
                </button>
              </li>
            ))}
            {!res.entities.length && <li className="text-muted">No people, vehicles or objects seen.</li>}
          </ul>
        </section>
      </div>
      <section className="card p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="eyebrow">Frame index</div>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="show all truck events, or 23:30:05" className="input min-w-48 flex-1" aria-label="Search frames by object or time" />
          <button className="btn btn-ghost" onClick={download}>Download JSON</button>
        </div>
        <table className="mt-3 w-full text-sm">
          <tbody>
            {hits.map((f) => (
              <tr key={f.index} className="border-t border-line align-top">
                <td className="mono py-1.5 pr-3 text-[11px] whitespace-nowrap text-muted"><button onClick={() => seek(f.index)} className="hover:text-brand">{f.time}</button></td>
                <td className="py-1.5 pr-3">{f.caption}</td>
                <td className="mono py-1.5 text-[11px] text-muted">{f.objects.map((o) => `${o.ref} ${o.label}`).join(", ") || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!hits.length && <p className="mt-2 text-sm text-muted">No frame matches.</p>}
      </section>
    </div>
  );
}
