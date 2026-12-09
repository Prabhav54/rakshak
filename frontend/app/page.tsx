"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import SiteMap, { type Pin } from "@/components/SiteMap";
import { FrameChip, Kpi, Loading, SeverityBadge, SourceBadge, hhmm, hhmmss, zoneName } from "@/components/ui";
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
  const sevCount = (s: string) => pastAlerts.filter((a) => a.severity === s).length;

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
  const feed = [...pastAlerts].reverse().slice(0, 5);
  if (focused && !feed.includes(focused)) feed.unshift(focused);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="eyebrow">Mission control · {scenario === "day1" ? "8 Dec 2026" : "9 Dec 2026"} · Maple Residence</div>
          <h1 className="mt-2 text-3xl font-medium tracking-tight">
            One dock, one drone, a whole day <span className="font-serif italic text-brand">remembered</span>
          </h1>
          {summaries?.day.one_sentence && <p className="mt-2 max-w-3xl text-text-2">{summaries.day.one_sentence}</p>}
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="eyebrow">Jump to incident</span>
          <select
            className="input max-w-[min(28rem,80vw)]"
            value=""
            onChange={(e) => {
              if (e.target.value) jump(e.target.value);
            }}
          >
            <option value="">Choose…</option>
            {alerts
              .filter((a) => a.severity !== "INFO")
              .map((a) => (
                <option key={a.alert_id} value={a.alert_id}>
                  {hhmm(a.sec)} · {a.message}
                </option>
              ))}
          </select>
        </label>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
        <Kpi label="Frames" value={`${idx + 1}/${frames.length}`} hint="Frames processed so far in this replay" />
        <Kpi label="Entities seen" value={seenSoFar} />
        <Kpi label="Emergency" value={<span className={sevCount("EMERGENCY") ? "text-critical" : ""}>{sevCount("EMERGENCY")}</span>} />
        <Kpi label="Critical" value={<span className={sevCount("CRITICAL") ? "text-critical" : ""}>{sevCount("CRITICAL")}</span>} />
        <Kpi label="Warning" value={<span className={sevCount("WARNING") ? "text-warn" : ""}>{sevCount("WARNING")}</span>} />
        <Kpi label="Mission" value={mission?.id || "-"} />
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <section className="card p-4" aria-label="Site map">
          <div className="mb-2 flex items-center justify-between">
            <div className="eyebrow">Site map</div>
            <div className="mono flex gap-3 text-[10px] text-muted">
              <span><span className="text-ok">●</span> resident / expected</span>
              <span><span className="text-warn">●</span> unknown</span>
              <span><span className="text-critical">●</span> alerted</span>
              <span><span className="text-info">●</span> animal</span>
            </div>
          </div>
          <SiteMap
            activeZone={f?.z}
            drone={f && f.x !== null ? { x: f.x, y: f.y!, h: f.h } : null}
            path={path}
            pins={pins}
            alertZones={[...new Set(pastAlerts.filter((a) => a.sec > sec - 1800 && a.zone).map((a) => a.zone!))]}
          />
          <div className="mt-3 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <button className="btn" onClick={replay} aria-label="Replay the day from 00:00">
                Replay day
              </button>
              <button className="btn btn-ghost" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause replay" : "Play replay"}>
                {playing ? "Pause" : "Play"}
              </button>
              <button className="btn btn-ghost" onClick={() => setIdx(Math.max(0, idx - 1))} aria-label="Previous frame">
                ←
              </button>
              <button className="btn btn-ghost" onClick={() => setIdx(Math.min(frames.length - 1, idx + 1))} aria-label="Next frame">
                →
              </button>
              <div className="flex items-center gap-1" role="group" aria-label="Replay speed">
                {SPEEDS.map((s) => (
                  <button key={s} onClick={() => setSpeed(s)} aria-pressed={speed === s} className={`mono rounded-sm px-2 py-1 text-[11px] ${speed === s ? "bg-surface-2 text-brand" : "text-muted hover:text-text"}`}>
                    {s} fps
                  </button>
                ))}
              </div>
              <span className="mono ml-auto text-lg">{hhmmss(sec)}</span>
            </div>
            <input type="range" min={0} max={frames.length - 1} value={idx} onChange={(e) => setIdx(Number(e.target.value))} className="w-full accent-[#d95b28]" aria-label="Scrub through the day" />
            <div className="flex flex-wrap gap-1" aria-label="Missions">
              {missions.map((m) => (
                <button
                  key={m.id}
                  onClick={() => {
                    setIdx(m.start);
                    lastSec.current = frames[m.start].s - 1;
                  }}
                  className={`mono rounded-sm border px-2 py-1 text-[10px] ${mission?.id === m.id ? "border-brand text-brand" : "border-line text-muted hover:text-text"}`}
                  title={`${m.id} ${hhmm(m.from)}–${hhmm(m.to)}`}
                >
                  {m.id} {hhmm(m.from)}
                </button>
              ))}
            </div>
          </div>
        </section>

        <div className="space-y-5">
          {f && (
            <section className="card p-4" aria-label="Current frame">
              <div className="flex items-center justify-between">
                <div className="eyebrow">Live frame</div>
                <FrameChip id={f.id} />
              </div>
              <p className="mt-3 min-h-[3.5rem] text-lg leading-snug">{f.d}</p>
              <div className="mono mt-3 rounded border border-line bg-bg px-3 py-2 text-xs text-text-2">
                Time {hhmm(f.s)}, location: {zoneName(f.z)}
              </div>
              <div className="mono mt-3 grid grid-cols-4 gap-2 text-[11px]">
                <Tele label="Phase" value={f.p} warn={f.p === "RTH"} />
                <Tele label="Battery" value={`${f.b}%`} warn={f.b < 25} />
                <Tele label="Wind" value={`${f.w} m/s`} warn={f.w > 10} />
                <Tele label="GPS" value={f.g ? "OK" : "LOST"} warn={!f.g} />
              </div>
            </section>
          )}

          <section className="card p-4" aria-label="Alerts so far">
            <div className="flex items-center justify-between">
              <div className="eyebrow">Alerts so far</div>
              <Link href="/alerts" className="text-xs text-muted hover:text-brand">All alerts →</Link>
            </div>
            <ul className="mt-3 space-y-2">
              {feed.length === 0 && <li className="text-sm text-muted">Nothing yet.</li>}
              {feed.map((a) => (
                <li key={a.alert_id} className={`flex flex-wrap items-center gap-2 rounded text-sm ${a.alert_id === focus ? "-mx-2 bg-brand-tint px-2 py-1.5 ring-1 ring-brand" : ""}`}>
                  <SeverityBadge s={a.severity} />
                  <span className="flex-1">{a.message}</span>
                  {a.source === "llm" && <SourceBadge source="llm" />}
                  {a.sec > sec && <span className="mono text-[10px] text-muted">raised {hhmm(a.sec)}</span>}
                </li>
              ))}
            </ul>
          </section>

          <section className="card p-4" aria-label="Activity log">
            <div className="eyebrow">Activity log</div>
            <ul className="mono mt-3 max-h-56 space-y-1.5 overflow-y-auto text-xs text-text-2 scroll-thin">
              {[...pastLogs].reverse().slice(0, 30).map((l, i) => (
                <li key={i}>
                  <button className="text-left hover:text-brand" onClick={() => openFrame(l.frame_id)}>
                    {l.text}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>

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

function Tele({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className={`rounded border px-2 py-1.5 ${warn ? "border-critical/60 text-critical" : "border-line"}`}>
      <div className="text-[9px] tracking-widest text-muted uppercase">{label}</div>
      <div>{value}</div>
    </div>
  );
}
