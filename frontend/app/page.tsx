"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import SiteMap, { type Pin } from "@/components/SiteMap";
import { FrameChip, Loading, SeverityBadge, SourceBadge, hhmm, hhmmss, zoneName } from "@/components/ui";
import { useScenarioData, useStore, useTimeline } from "@/lib/store";
import type { Alert, Entity, LogLine, Summaries } from "@/lib/types";

const SPEEDS = [2, 8, 30, 90];

export default function MissionControlPage() {
  const { scenario } = useStore();
  // Keyed by scenario so the replay starts fresh when the day changes.
  return <MissionControl key={scenario} />;
}

function MissionControl() {
  const { scenario, openFrame } = useStore();
  const { data: frames } = useTimeline();
  const { data: alerts } = useScenarioData<Alert[]>("alerts");
  const { data: logs } = useScenarioData<LogLine[]>("logs");
  const { data: entities } = useScenarioData<Entity[]>("entities");
  const { data: summaries } = useScenarioData<Summaries>("summaries");

  // null = not touched yet: show the end of the day, with full-day totals.
  const [pos, setIdx] = useState<number | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(8);
  const [toasts, setToasts] = useState<Alert[]>([]);
  const lastSec = useRef(-1);
  const started = useRef(false);

  useEffect(() => {
    if (!frames || started.current || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    started.current = true;
    setIdx(0);
    setPlaying(true);
  }, [frames]);

  useEffect(() => {
    if (!playing || !frames) return;
    const t = setInterval(() => {
      setIdx((i) => {
        const cur = i ?? frames.length - 1;
        if (cur + 1 >= frames.length) {
          setPlaying(false);
          return cur;
        }
        return cur + 1;
      });
    }, 1000 / speed);
    return () => clearInterval(t);
  }, [playing, speed, frames]);

  // Space plays or pauses, arrows step one frame.
  useEffect(() => {
    if (!frames) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, select, textarea, button") && e.key === " ") return;
      if ((e.target as HTMLElement).closest("input, select, textarea")) return;
      if (e.key === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      }
      if (e.key === "ArrowRight") setIdx((i) => Math.min(frames.length - 1, (i ?? frames.length - 1) + 1));
      if (e.key === "ArrowLeft") setIdx((i) => Math.max(0, (i ?? frames.length - 1) - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [frames]);

  const idx = pos ?? (frames ? frames.length - 1 : 0);
  const f = frames?.[Math.min(idx, (frames?.length || 1) - 1)];
  const sec = f?.s ?? 0;

  // Alert toasts when the replay crosses an alert time.
  useEffect(() => {
    if (!alerts || !f) return;
    const prev = lastSec.current;
    lastSec.current = sec;
    if (prev < 0 || sec < prev || sec - prev > 3600) return;
    const fired = alerts.filter((a) => a.sec > prev && a.sec <= sec);
    if (fired.length) {
      setToasts((t) => [...fired, ...t].slice(0, 4));
      fired.forEach((a) => setTimeout(() => setToasts((t) => t.filter((x) => x.alert_id !== a.alert_id)), 6000));
    }
  }, [sec, alerts, f]);

  const missions = useMemo(() => {
    if (!frames) return [];
    const out: { id: string; start: number; end: number; from: number; to: number }[] = [];
    frames.forEach((fr, i) => {
      const id = fr.m.startsWith("V") ? out[out.length - 1]?.id ?? fr.m : fr.m;
      const last = out[out.length - 1];
      if (last && last.id === id) {
        last.end = i;
        last.to = fr.s;
      } else out.push({ id, start: i, end: i, from: fr.s, to: fr.s });
    });
    return out;
  }, [frames]);

  const entityById = useMemo(() => Object.fromEntries((entities || []).map((e) => [e.entity_id, e])), [entities]);
  const alertedEntities = useMemo(() => new Set((alerts || []).filter((a) => a.sec <= sec).flatMap((a) => a.entity_ids)), [alerts, sec]);

  if (!frames || !alerts || !logs) return <Loading label="Loading the day" />;

  const pastAlerts = alerts.filter((a) => a.sec <= sec);
  const pastLogs = logs.filter((l) => l.sec <= sec);
  const mission = missions.find((m) => idx >= m.start && idx <= m.end);
  const path = mission ? frames.slice(Math.max(mission.start, idx - 40), idx + 1).filter((x) => x.x !== null).map((x) => [x.x!, x.y!] as [number, number]) : [];
  // Every mover seen in the last 30 minutes, pinned where it was last seen.
  const lastSeen = new Map<string, { zone: string; s: number }>();
  for (let i = idx; i >= 0 && frames[i].s > sec - 1800; i--) {
    for (const id of frames[i].e || []) if (id && !lastSeen.has(id)) lastSeen.set(id, { zone: frames[i].z, s: frames[i].s });
  }
  const pins: Pin[] = [...lastSeen.entries()]
    .filter(([id]) => entityById[id] && ["person", "vehicle", "animal", "hazard"].includes(entityById[id].kind))
    .map(([id, at]) => {
      const e = entityById[id];
      return { id, zone: at.zone, label: e.name, stale: sec - at.s > 300, tone: alertedEntities.has(id) ? "alert" : e.kind === "animal" ? "animal" : e.known || e.expected ? "known" : "unknown" };
    });
  const seenSoFar = new Set(frames.slice(0, idx + 1).flatMap((x) => x.e || []).filter(Boolean)).size;
  // Jump to where the incident starts (its first evidence frame), not to when the alert was raised.
  const jump = (alertId: string) => {
    const a = alerts.find((x) => x.alert_id === alertId);
    if (!a) return;
    const ev = new Set(a.evidence_frame_ids);
    const hits = frames.map((x, i) => (ev.has(x.id) ? i : -1)).filter((i) => i >= 0);
    const i = hits.length ? Math.min(...hits) : frames.findIndex((x) => x.s >= a.sec);
    if (i < 0) return;
    setPlaying(false);
    setIdx(i);
    setFocus(a.alert_id);
    lastSec.current = frames[i].s;
  };
  const replay = () => {
    setFocus(null);
    setIdx(0);
    lastSec.current = -1;
    setPlaying(true);
  };
  const focused = alerts.find((a) => a.alert_id === focus);
  // Alerts with the same message and time (two tracked entities hit the same rule) show once, with a count.
  const grouped: { a: Alert; n: number }[] = [];
  for (const a of [...pastAlerts].reverse()) {
    const g = grouped.find((x) => x.a.message === a.message);
    if (g) g.n++;
    else grouped.push({ a, n: 1 });
  }
  const feed = grouped.slice(0, 5);
  if (focused && !feed.some((x) => x.a.alert_id === focused.alert_id)) feed.unshift({ a: focused, n: 1 });

  const seekSec = (target: number) => {
    let i = frames.findIndex((x) => x.s >= target);
    if (i < 0) i = frames.length - 1;
    setPlaying(false);
    setIdx(i);
    lastSec.current = frames[i].s - 1;
  };
  const sevCount = (s: string) => pastAlerts.filter((a) => a.severity === s).length;

  return (
    <div className="space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-medium tracking-tight">Mission control</h1>
          <p className="mono mt-0.5 text-[11px] tracking-wider text-muted uppercase">
            {scenario === "day1" ? "8 Dec" : scenario === "day2" ? "9 Dec" : scenario === "day3" ? "10 Dec" : scenario} · Maple Residence (simulated)
          </p>
          {summaries?.day.one_sentence && <p className="mt-1 max-w-4xl text-sm text-text-2">{summaries.day.one_sentence}</p>}
        </div>
        <Link href="/upload" className="btn shrink-0">Analyse your video</Link>
        <select className="input w-64 shrink-0" value="" aria-label="Jump to an incident"
          onChange={(e) => e.target.value && jump(e.target.value)}>
          <option value="">Jump to incident…</option>
          {alerts.filter((a) => a.severity !== "INFO").map((a) => (
            <option key={a.alert_id} value={a.alert_id}>{hhmm(a.sec)} · {a.message}</option>
          ))}
        </select>
      </div>

      <div className="mono flex flex-wrap gap-x-5 gap-y-1 rounded border border-line bg-surface px-3 py-2 text-xs">
        <Stat label="Frame" value={`${idx + 1}/${frames.length}`} />
        <Stat label="Mission" value={mission?.id || "-"} />
        <Stat label="Entities seen" value={seenSoFar} />
        <Stat label="Emergency" value={sevCount("EMERGENCY")} tone={sevCount("EMERGENCY") ? "text-critical" : ""} />
        <Stat label="Critical" value={sevCount("CRITICAL")} tone={sevCount("CRITICAL") ? "text-critical" : ""} />
        <Stat label="Warning" value={sevCount("WARNING")} tone={sevCount("WARNING") ? "text-warn" : ""} />
        <span className="ml-auto text-sm text-text">{hhmmss(sec)}</span>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:h-[calc(100vh-345px)] lg:min-h-[420px] lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <section className="card flex min-h-0 flex-col justify-center p-3" aria-label="Site map">
          <div className="mx-auto w-full max-w-[min(100%,calc((100vh-400px)*4/3))]">
            <SiteMap
              activeZone={f?.z}
              drone={f && f.x !== null ? { x: f.x, y: f.y!, h: f.h } : null}
              path={path}
              pins={pins}
              glideMs={playing ? Math.round(1000 / speed) : 400}
              alertZones={[...new Set(pastAlerts.filter((a) => a.sec > sec - 1800 && a.zone).map((a) => a.zone!))]}
            />
          </div>
          <div className="mono mt-1 flex flex-wrap justify-center gap-3 text-[10px] text-muted">
            <span><span className="text-ok">●</span> resident / expected</span>
            <span><span className="text-warn">●</span> unknown</span>
            <span><span className="text-critical">●</span> alerted</span>
            <span><span className="text-info">●</span> animal</span>
          </div>
        </section>

        <div className="flex min-h-0 flex-col gap-3">
          {f && (
            <section className="card p-3" aria-label="Current frame">
              <div className="flex items-center justify-between">
                <div className="eyebrow">Live frame</div>
                <FrameChip id={f.id} />
              </div>
              <p className="mt-2 min-h-[3rem] leading-snug">{f.d}</p>
              <div className="mono mt-2 grid grid-cols-5 gap-1.5 text-[11px]">
                <Tele label="Zone" value={zoneName(f.z)} />
                <Tele label="Phase" value={f.p} warn={f.p === "RTH"} />
                <Tele label="Battery" value={`${f.b}%`} warn={f.b < 25} />
                <Tele label="Wind" value={`${f.w} m/s`} warn={f.w > 10} />
                <Tele label="GPS" value={f.g ? "OK" : "LOST"} warn={!f.g} />
              </div>
            </section>
          )}

          <section className="card p-3" aria-label="Alerts so far">
            <div className="flex items-center justify-between">
              <div className="eyebrow">Alerts so far</div>
              <Link href="/alerts" className="text-xs text-muted hover:text-brand">All alerts →</Link>
            </div>
            <ul className="mt-2 max-h-32 space-y-1.5 overflow-y-auto scroll-thin">
              {feed.length === 0 && <li className="text-sm text-muted">Nothing yet.</li>}
              {feed.map(({ a, n }) => (
                <li key={a.alert_id}>
                  <Link href={`/alerts#${a.alert_id}`} className={`flex flex-wrap items-center gap-2 rounded text-sm hover:text-brand ${a.alert_id === focus ? "-mx-2 bg-brand-tint px-2 py-1 ring-1 ring-brand" : ""}`}>
                    <SeverityBadge s={a.severity} />
                    <span className="flex-1">
                      {a.message}
                      {n > 1 && <span className="mono ml-2 text-[11px] text-muted" title={`${n} alerts with this message: the rule fired for ${n} tracked entities`}>×{n}</span>}
                    </span>
                    {a.source === "llm" && <SourceBadge source="llm" />}
                    {a.sec > sec && <span className="mono text-[10px] text-muted">raised {hhmm(a.sec)}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>

          <section className="card flex min-h-0 flex-1 flex-col p-3" aria-label="Activity log">
            <div className="eyebrow">Activity log</div>
            <ul className="mono mt-2 min-h-0 flex-1 space-y-1 overflow-y-auto text-xs text-text-2 scroll-thin">
              {[...pastLogs].reverse().slice(0, 40).map((l, i) => (
                <li key={i}>
                  <button className="text-left hover:text-brand" onClick={() => openFrame(l.frame_id)}>{l.text}</button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>

      <section className="card p-3" aria-label="Replay">
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn" onClick={replay} aria-label="Replay the day from 00:00">Replay day</button>
          <button className="btn btn-ghost" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause replay" : "Play replay"}>
            {playing ? "Pause" : "Play"}
          </button>
          <button className="btn btn-ghost" onClick={() => setIdx(Math.max(0, idx - 1))} aria-label="Previous frame">←</button>
          <button className="btn btn-ghost" onClick={() => setIdx(Math.min(frames.length - 1, idx + 1))} aria-label="Next frame">→</button>
          <div className="flex items-center gap-1" role="group" aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <button key={s} onClick={() => setSpeed(s)} aria-pressed={speed === s}
                className={`mono rounded-sm px-2 py-1 text-[11px] ${speed === s ? "bg-surface-2 text-brand" : "text-muted hover:text-text"}`}>
                {s} fps
              </button>
            ))}
          </div>
          <span className="mono ml-auto text-[11px] text-muted">space play · ← → step · click the bar to seek</span>
        </div>
        <Timeline sec={sec} missions={missions} alerts={alerts} onSeek={seekSec} onAlert={jump} />
      </section>

      <div className="fixed right-4 bottom-4 z-40 w-80 space-y-2" aria-live="polite">
        {toasts.map((a) => (
          <div key={a.alert_id} className={`toast card border-l-4 p-3 shadow-xl ${a.severity === "WARNING" ? "border-l-warn" : a.severity === "INFO" ? "border-l-info" : "border-l-critical"}`}>
            <div className="flex items-center gap-2">
              <SeverityBadge s={a.severity} />
              <SourceBadge source={a.source} />
            </div>
            <p className="mt-2 text-sm">{a.message}</p>
            {a.recommendation && <p className="mt-1 text-xs text-muted">→ {a.recommendation}</p>}
          </div>
        ))}
      </div>
    </div>
  );
}

function Stat({ label, value, tone = "" }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <span>
      <span className="text-muted">{label} </span>
      <span className={tone}>{value}</span>
    </span>
  );
}

const DAY = 86400;
const SEV_COLOR: Record<string, string> = { EMERGENCY: "#EF4444", CRITICAL: "#EF4444", WARNING: "#F2C202", INFO: "#1193D4" };

// 24 hours as one bar: patrols as blocks, alerts as ticks, the replay position as a line.
function Timeline({ sec, missions, alerts, onSeek, onAlert }: {
  sec: number; missions: { id: string; from: number; to: number }[]; alerts: Alert[];
  onSeek: (s: number) => void; onAlert: (id: string) => void;
}) {
  const pct = (s: number) => `${(100 * s) / DAY}%`;
  return (
    <div className="mt-3">
      <div className="relative h-9 cursor-pointer rounded-sm border border-line bg-bg" role="slider" aria-label="Time of day"
        aria-valuemin={0} aria-valuemax={DAY} aria-valuenow={sec} aria-valuetext={hhmmss(sec)} tabIndex={0}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          onSeek(Math.round(((e.clientX - r.left) / r.width) * DAY));
        }}>
        {missions.map((m) => (
          <div key={m.id + m.from} title={`${m.id} ${hhmm(m.from)}-${hhmm(m.to)}`}
            className="absolute top-1/2 h-3 -translate-y-1/2 rounded-[1px] bg-[#5a5a5a]"
            style={{ left: pct(m.from), width: `max(3px, ${pct(m.to - m.from)})` }} />
        ))}
        {alerts.map((a) => (
          <button key={a.alert_id} title={`${hhmm(a.sec)} ${a.message}`} aria-label={`${a.severity} alert at ${hhmm(a.sec)}: ${a.message}`}
            onClick={(e) => { e.stopPropagation(); onAlert(a.alert_id); }}
            className="absolute top-0 h-full w-[3px] -translate-x-1/2 hover:w-[5px]"
            style={{ left: pct(a.sec), background: SEV_COLOR[a.severity] }} />
        ))}
        <div className="pointer-events-none absolute top-[-3px] bottom-[-3px] w-[2px] bg-brand" style={{ left: pct(sec) }} />
      </div>
      <div className="mono relative mt-1 h-3 text-[10px] text-muted">
        {[0, 3, 6, 9, 12, 15, 18, 21].map((h) => (
          <span key={h} className="absolute -translate-x-1/2 first:translate-x-0" style={{ left: pct(h * 3600) }}>{String(h).padStart(2, "0")}:00</span>
        ))}
      </div>
    </div>
  );
}

function Tele({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className={`rounded border px-2 py-1.5 ${warn ? "border-critical/60 text-critical" : "border-line"}`}>
      <div className="text-[9px] tracking-widest text-muted uppercase">{label}</div>
      <div>{value}</div>
    </div>
  );
}
