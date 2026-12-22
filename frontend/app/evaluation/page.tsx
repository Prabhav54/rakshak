"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PrecisionRecallChart, TimeToAlertChart } from "@/components/EvalCharts";
import { Kpi, Loading, PageTitle } from "@/components/ui";
import { getData } from "@/lib/api";

interface Variant {
  tp: number;
  fn: number;
  fp: number;
  duplicates: number;
  precision: number;
  recall: number;
  f1: number;
  severity_agreement: number;
  mean_time_to_alert_s: number | null;
  details: { kind: string; expected_window: string; via: string; found: boolean; at: string | null; source: string | null; message: string | null; delay_s: number | null }[];
  false_positives: { id: string; at: string; kind: string; message: string; source: string }[];
  duplicate_alerts: { id: string; at: string; message: string }[];
}
interface Report {
  generated_at: string;
  days: Record<
    string,
    {
      truth_alerts: number;
      variants: Record<string, Variant>;
      perception: Record<string, Record<string, number>>;
      entity_facts: { fact: string; expected: number; got: number; ok: boolean }[];
      must_not_alert: string[];
      pipeline_ms_per_frame_without_llm: number;
      frames: number;
    }
  >;
  latency_by_model?: { job: string; model: string; calls: number; median_ms: number }[];
  llm_usage: Record<string, { calls: number; cache_hits: number; errors: number; models: string[]; median_latency_ms: number | null; max_latency_ms: number | null; input_tokens: number; output_tokens: number }>;
  video?: Record<string, unknown>;
  video_bay?: {
    alerts: { kind: string; window_s: number[]; found: boolean; at_s: number | null }[];
    false_positives: { kind: string; message: string }[];
    precision: number | null; recall: number | null;
    entities_expected: number; entities_found: number; entity_names: string[]; truth_note: string;
  } | null;
  pytest: { passed: number; failed: number; skipped: number; duration_s: number; summary_line: string; tests: { file: string; name: string; status: string; time_s: number; message: string }[] };
  experiments?: Record<string, unknown>;
}

const pct = (x: number) => `${Math.round(x * 100)}%`;
const COUNTS = new Set(["truth_objects", "spurious objects", "fixture state reports"]);
const PERCEPTION_LABELS: Record<string, string> = {
  "fixture state reports": "fixtures",
  "spurious objects": "extra",
  "object found": "found",
  truth_objects: "objects",
};

/** Plain "key: value" lines for the small experiment records. */
function describe(v: unknown, indent = ""): string {
  if (v === null || typeof v !== "object") return String(v);
  if (Array.isArray(v)) return v.map((x) => `${indent}- ${describe(x)}`).join("\n");
  return Object.entries(v)
    .map(([k, x]) => (x !== null && typeof x === "object" ? `${indent}${k}:\n${describe(x, indent + "  ")}` : `${indent}${k}: ${x}`))
    .join("\n");
}

export default function EvaluationPage() {
  const [r, setR] = useState<Report | null>(null);
  const [day, setDay] = useState("day1");
  useEffect(() => {
    getData<Report>("/api/eval", "eval.json").then(setR);
  }, []);
  if (!r) return <Loading />;
  const d = r.days[day];
  const shipped = Object.values(d.variants)[0];

  return (
    <div>
      <PageTitle eyebrow={`Generated ${r.generated_at}`} title="Evaluation">
        <div className="flex gap-1" role="group" aria-label="Day">
          {Object.keys(r.days).map((k) => (
            <button key={k} className={`btn ${day === k ? "" : "btn-ghost"}`} onClick={() => setDay(k)} aria-pressed={day === k}>
              {k.replace("day", "Day ")}
            </button>
          ))}
        </div>
      </PageTitle>
      <p className="-mt-2 mb-6 max-w-4xl text-sm text-text-2">
        Every number is computed by eval/run_eval.py against answer keys written before the agent ran.
        {day === "day3" && " Day 3 was kept out of development: its answer key was committed first and the agent ran on it once. Its first run is the \"shipped\" row and the held-out result. Everything else in the table was run after looking at it, with later code: the ablation rows and \"after v4 fixes\" use the current code (return, tampering and carried-item rules), \"rerun after re-ID fix\" the code before v4."}
        {day !== "day3" && " Days 1 and 2 were used while building, so their scores are optimistic; Day 3 is the unseen test."}
      </p>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Kpi label="Recall" value={pct(shipped.recall)} />
        <Kpi label="Precision" value={pct(shipped.precision)} />
        <Kpi label="F1" value={shipped.f1.toFixed(2)} />
        <Kpi label="Mean time to alert" value={shipped.mean_time_to_alert_s !== null ? `${shipped.mean_time_to_alert_s}s` : "-"} />
        <Kpi label={`Tests passed${r.pytest.skipped ? ` · ${r.pytest.skipped} skipped` : ""}`} hint="Skipped tests call the live Gemini API and run only when a key is set." value={<span className={r.pytest.failed ? "text-critical" : "text-ok"}>{r.pytest.passed}/{r.pytest.passed + r.pytest.failed}</span>} />
      </div>

      <section className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="card p-4">
          <div className="eyebrow mb-3">What each brain adds · {day}</div>
          <PrecisionRecallChart rows={Object.entries(d.variants).map(([name, v]) => ({ name, recall: v.recall, precision: v.precision, tp: v.tp, truth: d.truth_alerts, fp: v.fp }))} />
        </div>
        <div className="card p-4">
          <div className="eyebrow mb-3">Time to alert, shipped agent · {day}</div>
          <TimeToAlertChart rows={shipped.details.map((x) => ({ kind: x.kind, delay_s: x.delay_s, found: x.found, source: x.source }))} />
          <p className="mono mt-2 text-[10px] text-muted">From the start of the truth window to the first matching alert.</p>
        </div>
      </section>

      <section className="mt-8">
        <div className="eyebrow">Ablation table</div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="mono text-left text-[11px] tracking-wider text-muted uppercase">
              <tr className="border-b border-line">
                <th className="py-2">Variant</th>
                <th>Found</th>
                <th>Missed</th>
                <th>False +</th>
                <th>Duplicates</th>
                <th>Precision</th>
                <th>Recall</th>
                <th>F1</th>
              </tr>
            </thead>
            <tbody className="mono">
              {Object.entries(d.variants).map(([name, v], i) => (
                <tr key={name} className={`border-b border-line/60 ${i === 0 ? "text-text" : "text-text-2"}`}>
                  <td className="py-2 font-sans">{name}</td>
                  <td>{v.tp}/{d.truth_alerts}</td>
                  <td>{v.fn}</td>
                  <td>{v.fp}</td>
                  <td>{v.duplicates}</td>
                  <td>{pct(v.precision)}</td>
                  <td>{pct(v.recall)}</td>
                  <td>{v.f1.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div>
          <div className="eyebrow">Expected alerts (shipped agent)</div>
          <table className="mono mt-3 w-full text-xs">
            <thead className="text-left text-[10px] tracking-wider text-muted uppercase">
              <tr className="border-b border-line">
                <th className="py-1.5">Result</th>
                <th>Alert</th>
                <th>Expected</th>
                <th>Raised</th>
              </tr>
            </thead>
            <tbody>
              {shipped.details.map((x) => (
                <tr key={x.kind} className="border-b border-line/50">
                  <td className={`py-1.5 ${x.found ? "text-ok" : "text-critical"}`}>{x.found ? "✓ found" : "✗ missed"}</td>
                  <td className="text-text">{x.kind.replaceAll("_", " ")}</td>
                  <td className="text-muted">{x.expected_window} · {x.via}</td>
                  <td className="text-text-2">{x.found ? `${x.at} by ${x.source}` : "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shipped.false_positives.length > 0 && (
            <>
              <div className="eyebrow mt-6">False positives</div>
              <ul className="mt-2 space-y-1 text-sm text-text-2">
                {shipped.false_positives.map((x) => (
                  <li key={x.id}>
                    <span className="mono text-xs text-muted">{x.at} {x.source}</span> {x.message}
                  </li>
                ))}
              </ul>
            </>
          )}
          {shipped.duplicate_alerts.length > 0 && (
            <>
              <div className="eyebrow mt-6">Duplicates (same incident alerted twice)</div>
              <ul className="mt-2 space-y-1 text-sm text-text-2">
                {shipped.duplicate_alerts.map((x) => (
                  <li key={x.id}>
                    <span className="mono text-xs text-muted">{x.at}</span> {x.message}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
        <div className="space-y-6">
          <div>
            <div className="eyebrow">Must not alert</div>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-text-2">
              {d.must_not_alert.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </div>
          <div>
            <div className="eyebrow">Memory checks</div>
            <ul className="mt-3 space-y-1 text-sm">
              {d.entity_facts.map((f) => (
                <li key={f.fact} className={f.ok ? "text-ok" : "text-critical"}>
                  {f.ok ? "✓" : "✗"} {f.fact}: expected {f.expected}, got {f.got}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <div className="eyebrow">Perception accuracy vs ground truth</div>
            <div className="mt-3 overflow-x-auto">
              <table className="mono w-full min-w-[420px] text-xs">
                <thead className="text-left text-[10px] tracking-wider text-muted uppercase">
                  <tr className="border-b border-line">
                    <th className="py-1.5 pr-2">Parser</th>
                    {Object.keys(Object.values(d.perception)[0]).map((k) => (
                      <th key={k} className="px-1.5 text-right">{PERCEPTION_LABELS[k] || k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(d.perception).map(([name, v]) => (
                    <tr key={name} className="border-b border-line/50">
                      <td className="py-1.5 pr-2 font-sans text-sm">{name.startsWith("LLM") ? "Gemini Flash-Lite" : name}</td>
                      {Object.entries(v).map(([k, x]) => (
                        <td key={k} className="px-1.5 text-right">{COUNTS.has(k) ? x : pct(x)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mono mt-1.5 text-[10px] text-muted">Attributes are scored only where the frame text states them. Fixture reports are gates and doors the text mentions.</p>
          </div>
        </div>
      </section>

      {r.video_bay && (
        <section className="mt-10">
          <div className="eyebrow">Real clip vs hand-written truth · warehouse loading bay</div>
          <div className="mt-3 grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <ul className="space-y-1.5 text-sm">
              {r.video_bay.alerts.map((a) => (
                <li key={a.kind} className="flex flex-wrap gap-2">
                  <span className={`mono w-14 text-xs ${a.found ? "text-ok" : "text-critical"}`}>{a.found ? "✓ FOUND" : "✗ MISSED"}</span>
                  <span className="mono w-48 text-xs">{a.kind}</span>
                  <span className="mono text-xs text-muted">window {a.window_s[0]}-{a.window_s[1]}s{a.found && ` · raised at ${a.at_s}s`}</span>
                </li>
              ))}
              {r.video_bay.false_positives.map((f, i) => <li key={i} className="text-sm text-warn">False positive: {f.message}</li>)}
            </ul>
            <div className="mono space-y-1 text-xs text-text-2">
              <p>precision {r.video_bay.precision !== null ? pct(r.video_bay.precision) : "-"} · recall {r.video_bay.recall !== null ? pct(r.video_bay.recall) : "-"} · {r.video_bay.alerts.length} expected alerts (a check, not a statistic)</p>
              <p>entities: expected {r.video_bay.entities_expected}, found {r.video_bay.entities_found}</p>
              <p className="text-muted">{r.video_bay.entity_names.join(" · ")}</p>
              <p className="text-muted">{r.video_bay.truth_note}</p>
            </div>
          </div>
        </section>
      )}

      <section className="mt-10">
        <div className="eyebrow">Uploaded clips, analysed live · 8 short stock clips</div>
        <p className="mt-2 max-w-3xl text-sm text-text-2">
          Each clip run through <Link href="/upload" className="text-brand hover:underline">Analyse your video</Link> with the
          clip playing in real time. &quot;Raised after&quot; is the gap between the event in the clip and the alert on screen. Eight
          clips is a check, not a statistic; the last two are kept to show where it is weak.
        </p>
        <table className="mt-3 w-full text-sm">
          <thead className="mono text-left text-[11px] tracking-wider text-muted uppercase">
            <tr className="border-b border-line"><th className="py-2">Clip</th><th>Filmed at</th><th>Expected</th><th>Got</th><th>Raised after</th></tr>
          </thead>
          <tbody className="text-text-2">
            {UPLOAD_RESULTS.map(([clip, time, want, got, after, ok]) => (
              <tr key={clip} className="border-b border-line/60">
                <td className="py-2 text-text">{clip}</td>
                <td className="mono text-xs">{time}</td>
                <td>{want}</td>
                <td><span className={`mono mr-2 text-xs ${ok ? "text-ok" : "text-warn"}`}>{ok ? "✓" : "~"}</span>{got}</td>
                <td className="mono text-xs">{after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <details className="fold mt-10">
        <summary><span className="eyebrow">Model calls, latency and tokens</span><span className="text-xs text-muted">from the call log, every attempt counted</span></summary>
        <div className="fold-body">
        <div className="overflow-x-auto">
          <table className="mono w-full min-w-[720px] text-xs">
            <thead className="text-left text-muted uppercase">
              <tr className="border-b border-line">
                <th className="py-2">Job</th>
                <th>Models</th>
                <th>Calls</th>
                <th>Cache hits</th>
                <th title="Attempts that returned 503 (overloaded) or 429 (quota) and moved to the next model">Failed attempts</th>
                <th>Median latency</th>
                <th>Max</th>
                <th>Tokens in/out</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(r.llm_usage).map(([job, u]) => (
                <tr key={job} className="border-b border-line/60">
                  <td className="py-1.5 text-text">{job}</td>
                  <td className="text-text-2">{u.models.join(", ")}</td>
                  <td>{u.calls}</td>
                  <td>{u.cache_hits}</td>
                  <td className={u.errors ? "text-warn" : ""}>{u.errors}</td>
                  <td>{u.median_latency_ms !== null ? `${(u.median_latency_ms / 1000).toFixed(1)}s` : "-"}</td>
                  <td>{u.max_latency_ms !== null ? `${(u.max_latency_ms / 1000).toFixed(1)}s` : "-"}</td>
                  <td>
                    {u.input_tokens}/{u.output_tokens}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {r.latency_by_model && (
          <>
            <div className="eyebrow mt-8">Median latency per model (real calls only, cache hits excluded)</div>
            <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {r.latency_by_model.map((x) => (
                <div key={x.job + x.model} className="mono flex justify-between rounded border border-line px-3 py-2 text-xs">
                  <span className="text-text-2">
                    {x.job} · {x.model}
                  </span>
                  <span>
                    {(x.median_ms / 1000).toFixed(1)}s <span className="text-muted">n={x.calls}</span>
                  </span>
                </div>
              ))}
            </div>
          </>
        )}
        <p className="mono mt-2 text-[11px] text-muted">
          Without LLM calls the pipeline costs {d.pipeline_ms_per_frame_without_llm} ms per frame on a laptop CPU. Failed attempts are 503
          (model overloaded) or 429 (free-tier quota); each one moved to the next model in the chain. The agent count also includes a
          period when its tool results were sent in a format one model rejected (fixed).
        </p>
        </div>
      </details>

      {r.experiments && Object.keys(r.experiments).length > 0 && (
        <details className="fold mt-4">
          <summary><span className="eyebrow">Experiments and fixes, measured</span><span className="text-xs text-muted">{Object.keys(r.experiments).length} records</span></summary>
          <div className="fold-body grid gap-3 md:grid-cols-2">
            {Object.entries(r.experiments).map(([name, v]) => (
              <div key={name} className="card p-4">
                <div className="text-sm font-medium">{name}</div>
                <pre className="mono mt-2 overflow-x-auto text-[11px] leading-relaxed whitespace-pre-wrap text-text-2">
                  {describe(v)}
                </pre>
              </div>
            ))}
          </div>
        </details>
      )}

      <details className="fold mt-4">
        <summary><span className="eyebrow">Test suite</span><span className={`mono text-xs ${r.pytest.failed ? "text-critical" : "text-ok"}`}>{r.pytest.summary_line}</span></summary>
        <ul className="fold-body mono grid grid-cols-[minmax(0,1fr)] gap-x-6 gap-y-1 text-xs md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          {r.pytest.tests.map((t) => (
            <li key={t.file + t.name} className="flex min-w-0 gap-2" title={t.message || `${t.file} ${t.name}`}>
              <span className={t.status === "passed" ? "text-ok" : t.status === "skipped" ? "text-warn" : "text-critical"}>
                {t.status === "passed" ? "PASS" : t.status === "skipped" ? "SKIP" : "FAIL"}
              </span>
              <span className="text-muted">{t.file}</span>
              <span className="min-w-0 truncate text-text-2">{t.name}</span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

// Measured on the live upload page (Pexels clips, listed in data/videos/SOURCES.md).
const UPLOAD_RESULTS: [string, string, string, string, string, boolean][] = [
  ["Building on fire, from a drone", "14:00", "EMERGENCY", "EMERGENCY: fire and smoke on the roof", "not timed", true],
  ["Masked person tapes over a camera", "23:30", "CRITICAL", "CRITICAL: covering or damaging a camera", "8.2 s", true],
  ["Person climbs a fence", "23:30", "CRITICAL", "CRITICAL: climbing at the fence", "4.5 s", true],
  ["Person tries a car door", "23:30", "CRITICAL", "CRITICAL: tampering on the street", "4.6 s", true],
  ["Dog walk on a riverside path", "23:30", "nothing", "all clear (public path)", "-", true],
  ["Forklift loading a truck", "14:00", "nothing", "all clear (daytime work)", "-", true],
  ["Masked driver, robbery (gun never in view)", "23:30", "unclear", "WARNING only: people at night", "-", false],
  ["Bike theft in near darkness", "23:30", "CRITICAL", "weak WARNING: frames too dark to read", "-", false],
];
