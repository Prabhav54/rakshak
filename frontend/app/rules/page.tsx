"use client";

import { useEffect, useState } from "react";
import { FrameChip, Loading, PageTitle, SeverityBadge } from "@/components/ui";
import { getData, live } from "@/lib/api";
import type { Severity } from "@/lib/types";

interface Rule {
  id: string;
  kind: string;
  category: string;
  severity: Severity;
  when: Record<string, unknown>;
  message: string;
  recommendation: string;
  action: { type: string; seconds?: number };
  cooldown_min: number;
  cooldown_by: string;
}
interface RulesFile {
  rules: Rule[];
  suppress: { id: string; reason: string; entity_kind?: string[] }[];
}
interface Backtest {
  [day: string]: { would_fire: number; fires: { time: string; message: string; evidence: string[] }[]; suppressed: number };
}
interface Compiled {
  ok: boolean;
  error?: string;
  explanation?: string;
  rule?: Rule;
  yaml?: string;
  diff?: string;
  model?: string;
  backtest?: Backtest;
}

const EXAMPLES = [
  "Warn me if a parcel disappears from the porch",
  "Tell me whenever a vehicle leaves through the gate",
  "Alert me if anyone is near the pool after 10pm",
  "Let me know if someone stays on the driveway for more than 5 minutes at night",
];

const describeWhen = (w: Record<string, unknown>) =>
  Object.entries(w)
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`)
    .join(" · ");

export default function RulesPage() {
  const [file, setFile] = useState<RulesFile | null>(null);
  const [examples, setExamples] = useState<Record<string, Compiled>>({});
  const [text, setText] = useState(EXAMPLES[0]);
  const [res, setRes] = useState<Compiled | null>(null);
  const [busy, setBusy] = useState(false);
  const [approved, setApproved] = useState<Rule[]>([]);

  useEffect(() => {
    getData<RulesFile>("/api/rules", "rules.json").then(setFile);
    fetch("/snapshot/rule_examples.json").then((r) => (r.ok ? r.json() : {})).then(setExamples).catch(() => {});
    // eslint-disable-next-line react-hooks/set-state-in-effect -- browser-only storage, read after hydration
    setApproved(JSON.parse(window.localStorage.getItem("rakshak.approvedRules") || "[]"));
  }, []);

  async function compile(t: string) {
    setBusy(true);
    setRes(null);
    try {
      setRes(await live<Compiled>("/api/rules/compile", { text: t }, 60000));
    } catch (e) {
      const cached = examples[t.trim().toLowerCase()];
      setRes(cached || { ok: false, error: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  function approve() {
    if (!res?.rule) return;
    const next = [...approved.filter((r) => r.message !== res.rule!.message), { ...res.rule, id: `U${approved.length + 1}` }];
    setApproved(next);
    window.localStorage.setItem("rakshak.approvedRules", JSON.stringify(next));
  }

  if (!file) return <Loading />;
  return (
    <div>
      <PageTitle eyebrow="Brain 1 · deterministic rules" title="Rules you can" accent="read" />
      <p className="-mt-2 mb-6 max-w-3xl text-sm text-text-2">
        Single-moment alerts come from these YAML rules: fast, auditable, and never overridden by the LLM. The first version of
        this file was drafted by Gemini from the rule schema and then reviewed by hand (each change is marked in the file). The
        LLM reasoner only adds pattern alerts on top.
      </p>

      <section className="card mb-10 p-5">
        <div className="eyebrow">Write a rule in plain English</div>
        <form
          className="mt-3 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            compile(text);
          }}
        >
          <input className="input min-w-[300px] flex-1 text-base" value={text} onChange={(e) => setText(e.target.value)} aria-label="Rule in plain English" />
          <button className="btn" disabled={busy}>
            {busy ? "Compiling" : "Compile"}
          </button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((x) => (
            <button
              key={x}
              className="rounded-sm border border-line px-2 py-1 text-xs text-text-2 hover:border-brand hover:text-brand"
              onClick={() => {
                setText(x);
                compile(x);
              }}
            >
              {x}
            </button>
          ))}
        </div>
        {res && !res.ok && <p className="mt-4 text-sm text-warn">{res.error}</p>}
        {res?.ok && res.rule && (
          <div className="mt-5 grid gap-5 lg:grid-cols-2">
            <div>
              <p className="text-sm text-text-2">{res.explanation}</p>
              <pre className="mono mt-3 overflow-x-auto rounded border border-ok/40 bg-ok/5 p-3 text-xs leading-relaxed text-ok">{res.diff}</pre>
              <div className="mt-3 flex items-center gap-3">
                <button className="btn" onClick={approve}>
                  Approve rule
                </button>
                <span className="mono text-[11px] text-muted">compiled by {res.model} · schema-validated</span>
              </div>
            </div>
            <div>
              <div className="eyebrow">Backtest on stored history</div>
              {res.backtest &&
                Object.entries(res.backtest).map(([day, b]) => (
                  <div key={day} className="mt-3">
                    <div className="text-sm">
                      <span className="mono text-brand">{day}</span>: would have fired <b>{b.would_fire}</b> time{b.would_fire === 1 ? "" : "s"}
                      {b.suppressed ? `; ${b.suppressed} more matched but were held back by an existing suppression or the allowlist` : ""}
                    </div>
                    <ul className="mt-1 space-y-1">
                      {b.fires.slice(0, 6).map((f, i) => (
                        <li key={i} className="flex flex-wrap items-center gap-2 text-xs text-text-2">
                          <span className="mono text-muted">{f.time}</span> {f.message} {f.evidence[0] && <FrameChip id={f.evidence[0]} />}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
            </div>
          </div>
        )}
      </section>

      {approved.length > 0 && (
        <section className="mb-10">
          <div className="eyebrow">Approved this session (stored in your browser)</div>
          <ul className="mt-3 space-y-2">
            {approved.map((r) => (
              <li key={r.id} className="card flex flex-wrap items-center gap-3 p-3 text-sm">
                <SeverityBadge s={r.severity} /> <span className="flex-1">{r.message}</span>
                <span className="mono text-xs text-muted">{describeWhen(r.when)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <div className="eyebrow">Live rule set · data/rules.yaml</div>
        <ul className="mt-3 grid gap-3 md:grid-cols-2">
          {file.rules.map((r) => (
            <li key={r.id} className="card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="mono text-brand">{r.id}</span>
                <SeverityBadge s={r.severity} />
                <span className="mono text-[11px] text-muted uppercase">
                  {r.category} · {r.kind}
                </span>
              </div>
              <p className="mt-2">{r.message}</p>
              <p className="mono mt-2 text-[11px] leading-relaxed text-muted">when {describeWhen(r.when)}</p>
              <p className="mt-2 text-xs text-text-2">→ {r.recommendation}</p>
              <p className="mono mt-1 text-[11px] text-muted">
                action {r.action.type}
                {r.action.seconds && r.action.type !== "notify" ? ` ${r.action.seconds}s` : ""} · cooldown {r.cooldown_min} min per {r.cooldown_by}
              </p>
            </li>
          ))}
        </ul>
        <div className="eyebrow mt-8">Suppressions</div>
        <ul className="mt-3 space-y-2">
          {file.suppress.map((s) => (
            <li key={s.id} className="card p-3 text-sm">
              <span className="mono text-brand">{s.id}</span> {s.reason} <span className="mono text-xs text-muted">({s.entity_kind?.join(", ")})</span>
            </li>
          ))}
          <li className="card p-3 text-sm text-text-2">Allowlisted residents and expected visitors in the owner context are skipped by every rule marked unknown_only.</li>
        </ul>
      </section>
    </div>
  );
}
