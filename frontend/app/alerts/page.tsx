"use client";

import { useEffect, useMemo, useState } from "react";
import { FrameChip, Loading, PageTitle, SEV_ORDER, SeverityBadge, SourceBadge, hhmm, zoneName } from "@/components/ui";
import { useScenarioData, useStore } from "@/lib/store";
import type { Alert, Extras } from "@/lib/types";

type Status = "open" | "acked" | "dismissed" | "false_positive";

export default function AlertsPage() {
  const { scenario } = useStore();
  const { data: alerts } = useScenarioData<Alert[]>("alerts");
  const { data: extras } = useScenarioData<Extras>("extras");
  const [sort, setSort] = useState<"severity" | "time">("severity");
  const [source, setSource] = useState<"all" | "rule" | "llm">("all");
  const [status, setStatus] = useState<Record<string, Status>>({});
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    // Saved review status lives in the browser; read it after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setStatus(JSON.parse(window.localStorage.getItem(`rakshak.status.${scenario}`) || "{}"));
  }, [scenario]);
  const mark = (id: string, s: Status) => {
    const next = { ...status, [id]: s };
    setStatus(next);
    window.localStorage.setItem(`rakshak.status.${scenario}`, JSON.stringify(next));
  };

  const list = useMemo(() => {
    const l = (alerts || []).filter((a) => source === "all" || a.source === source);
    return [...l].sort((a, b) => (sort === "time" ? a.sec - b.sec : SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || a.sec - b.sec));
  }, [alerts, sort, source]);

  if (!alerts) return <Loading />;
  const reasonerFor = (a: Alert) =>
    extras?.reasoner_trace.flatMap((t) => (t.raw || []).map((r) => ({ ...r, model: t.model }))).find((r) => r.message === a.message);

  return (
    <div>
      <PageTitle eyebrow={`Alerts · ${alerts.length} raised`} title="What needed" accent="attention">
        <div className="flex flex-wrap gap-2">
          <select className="input" value={sort} onChange={(e) => setSort(e.target.value as "severity" | "time")} aria-label="Sort">
            <option value="severity">Sort by severity</option>
            <option value="time">Sort by time</option>
          </select>
          <select className="input" value={source} onChange={(e) => setSource(e.target.value as "all")} aria-label="Source">
            <option value="all">Rules + LLM</option>
            <option value="rule">Rules only</option>
            <option value="llm">LLM reasoner only</option>
          </select>
        </div>
      </PageTitle>

      <ul className="space-y-3">
        {list.map((a) => {
          const st = status[a.alert_id] || "open";
          const actions = extras?.actions.filter((x) => x.alert_id === a.alert_id) || [];
          const r = a.source === "llm" ? reasonerFor(a) : null;
          const expanded = open === a.alert_id;
          return (
            <li key={a.alert_id} id={a.alert_id} className={`card p-4 ${st !== "open" ? "opacity-60" : ""}`}>
              <div className="flex flex-wrap items-center gap-2">
                <SeverityBadge s={a.severity} />
                <SourceBadge source={a.source} confidence={a.source === "llm" ? a.confidence : undefined} />
                <span className="mono text-[11px] text-muted">
                  {a.alert_id} · {hhmm(a.sec)} · {a.category} · {zoneName(a.zone)}
                </span>
                {st !== "open" && <span className="mono text-[11px] text-ok uppercase">{st.replace("_", " ")}</span>}
              </div>
              <p className="mt-2 text-lg">{a.message}</p>
              {a.recommendation && (
                <p className="mt-1 text-sm text-text-2">
                  <span className="mono text-[11px] tracking-wider text-brand uppercase">Recommendation</span> {a.recommendation}
                </p>
              )}
              {actions.map((x, i) => (
                <p key={i} className="mono mt-1 text-xs text-info">↳ {x.text}</p>
              ))}
              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                <span className="mono text-[11px] text-muted">EVIDENCE</span>
                {a.evidence_frame_ids.slice(0, 8).map((id) => (
                  <FrameChip key={id} id={id} />
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button className="btn btn-ghost" onClick={() => setOpen(expanded ? null : a.alert_id)} aria-expanded={expanded}>
                  {expanded ? "Hide why" : "Why?"}
                </button>
                <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "acked")}>Acknowledge</button>
                <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "false_positive")}>False positive</button>
                <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "dismissed")}>Dismiss</button>
                {st !== "open" && <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "open")}>Reopen</button>}
              </div>
              {expanded && (
                <div className="mt-3 rounded border border-line bg-bg p-3 text-sm text-text-2">
                  {a.source === "rule" ? (
                    <p>
                      Deterministic rule <span className="mono text-brand">{a.rule_id}</span> matched an event. Rules are auditable and the LLM
                      cannot override or downgrade them. See the full rule on the Rules page.
                    </p>
                  ) : r ? (
                    <>
                      <p>{r.reasoning}</p>
                      <p className="mono mt-2 text-xs text-muted">
                        Reasoner model {r.model} · confidence {Math.round(r.confidence * 100)}% · evidence checked against the index
                      </p>
                    </>
                  ) : (
                    <p>Raised by the LLM reasoner.</p>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      {extras && extras.decisions.length > 0 && (
        <section className="mt-10">
          <div className="eyebrow">Not alerted, on purpose</div>
          <p className="mt-2 max-w-2xl text-sm text-text-2">
            Every time a rule matched but the entity was a resident, an expected visitor or wildlife, the agent wrote down why it stayed quiet.
          </p>
          <ul className="mt-3 divide-y divide-line rounded border border-line">
            {extras.decisions.map((d, i) => (
              <li key={i} className="mono flex flex-wrap gap-3 px-3 py-2 text-xs">
                <span className="text-muted">{d.ts.slice(11, 16)}</span>
                <span className="text-brand">{d.entity_id}</span>
                <span>{zoneName(d.zone)}</span>
                <span className="text-muted">rule {d.rule_id}</span>
                <span className="text-ok">suppressed: {d.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
