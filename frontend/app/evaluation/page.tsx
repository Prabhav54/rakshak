"use client";

import { useEffect, useState } from "react";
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
  pytest: { passed: number; failed: number; skipped: number; duration_s: number; summary_line: string; tests: { file: string; name: string; status: string; time_s: number; message: string }[] };
  experiments?: Record<string, unknown>;
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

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
      <PageTitle eyebrow={`Evaluation · generated ${r.generated_at}`} title="Does it" accent="work?">
        <div className="flex gap-1" role="group" aria-label="Day">
          {Object.keys(r.days).map((k) => (
            <button key={k} className={`btn ${day === k ? "" : "btn-ghost"}`} onClick={() => setDay(k)} aria-pressed={day === k}>
              {k}
            </button>
          ))}
        </div>
      </PageTitle>
      <p className="-mt-2 mb-6 max-w-3xl text-sm text-text-2">
        Each scripted day has a ground-truth file written before the agent ran: which alerts should fire and when, and what must
        not alert. Every number here is computed by <span className="mono">eval/run_eval.py</span> from the same outputs the
        dashboard shows. Nothing is typed in by hand.
      </p>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Kpi label="Recall" value={pct(shipped.recall)} />
        <Kpi label="Precision" value={pct(shipped.precision)} />
        <Kpi label="F1" value={shipped.f1.toFixed(2)} />
        <Kpi label="Mean time to alert" value={shipped.mean_time_to_alert_s !== null ? `${shipped.mean_time_to_alert_s}s` : "-"} />
        <Kpi label="Tests" value={<span className={r.pytest.failed ? "text-critical" : "text-ok"}>{r.pytest.passed}/{r.pytest.passed + r.pytest.failed + r.pytest.skipped}</span>} />
      </div>

      <section className="mt-8">
        <div className="eyebrow">Ablation: what each brain adds</div>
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

      <section className="mt-8 grid gap-6 lg:grid-cols-2">
        <div>
          <div className="eyebrow">Expected alerts (shipped agent)</div>
          <ul className="mt-3 space-y-1.5">
            {shipped.details.map((x) => (
              <li key={x.kind} className="flex flex-wrap items-center gap-2 text-sm">
                <span className={`mono w-14 text-xs ${x.found ? "text-ok" : "text-critical"}`}>{x.found ? "✓ FOUND" : "✗ MISSED"}</span>
                <span className="mono w-44 text-xs text-text">{x.kind}</span>
                <span className="mono text-xs text-muted">
                  window {x.expected_window} · via {x.via}
                  {x.found && ` · raised ${x.at} by ${x.source}`}
                </span>
              </li>
            ))}
          </ul>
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
            <table className="mono mt-3 w-full text-xs">
              <thead className="text-left text-muted">
                <tr>
                  <th className="py-1">Parser</th>
                  {Object.keys(Object.values(d.perception)[0]).map((k) => (
                    <th key={k}>{k}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {Object.entries(d.perception).map(([name, v]) => (
                  <tr key={name} className="border-t border-line/60">
                    <td className="py-1.5 font-sans text-sm">{name}</td>
                    {Object.entries(v).map(([k, x]) => (
                      <td key={k}>{k === "truth_objects" || k === "spurious objects" ? x : pct(x)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="mt-10">
        <div className="eyebrow">Model calls, latency and cost (from the call log)</div>
        <div className="mt-3 overflow-x-auto">
          <table className="mono w-full min-w-[720px] text-xs">
            <thead className="text-left text-muted uppercase">
              <tr className="border-b border-line">
                <th className="py-2">Job</th>
                <th>Models</th>
                <th>Calls</th>
                <th>Cache hits</th>
                <th>Errors</th>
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
          Without LLM calls the pipeline costs {d.pipeline_ms_per_frame_without_llm} ms per frame on a laptop CPU. Errors are mostly 503
          (model overloaded) on the free tier; the adapter falls back to the next model in the chain.
        </p>
      </section>

      {r.experiments && Object.keys(r.experiments).length > 0 && (
        <section className="mt-10">
          <div className="eyebrow">Experiments and fixes, measured</div>
          <p className="mt-2 max-w-3xl text-sm text-text-2">
            Problems found while building, scored on outputs saved before each fix. The write-up is in docs/EXPERIMENTS.md.
          </p>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            {Object.entries(r.experiments).map(([name, v]) => (
              <div key={name} className="card p-4">
                <div className="text-sm font-medium">{name}</div>
                <pre className="mono mt-2 overflow-x-auto text-[11px] leading-relaxed whitespace-pre-wrap text-text-2">
                  {describe(v)}
                </pre>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="mt-10">
        <div className="eyebrow">Test suite · {r.pytest.summary_line}</div>
        <ul className="mono mt-3 grid gap-x-6 gap-y-1 text-xs md:grid-cols-2">
          {r.pytest.tests.map((t) => (
            <li key={t.file + t.name} className="flex gap-2" title={t.message}>
              <span className={t.status === "passed" ? "text-ok" : t.status === "skipped" ? "text-warn" : "text-critical"}>
                {t.status === "passed" ? "PASS" : t.status === "skipped" ? "SKIP" : "FAIL"}
              </span>
              <span className="text-muted">{t.file}</span>
              <span className="text-text-2">{t.name}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
