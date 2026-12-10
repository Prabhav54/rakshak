"use client";

import { useEffect, useMemo, useState } from "react";
import { FrameChip, Loading, PageTitle, SEV_ORDER, SeverityBadge, SourceBadge, hhmm, zoneName } from "@/components/ui";
import { useScenarioData, useStore } from "@/lib/store";
import type { Alert, Extras } from "@/lib/types";

type Status = "open" | "acked" | "dismissed" | "false_positive";
const STEP_LABEL: Record<string, string> = {
  raised: "Raised", escalated: "Escalated", verified: "Verified", recommend: "Recommended", conflict: "Conflict resolved",
  returned: "Returned", update: "Also seen",
};

export default function AlertsPage() {
  const { scenario } = useStore();
  const { data: alerts } = useScenarioData<Alert[]>("alerts");
  const { data: extras } = useScenarioData<Extras>("extras");
  const [sort, setSort] = useState<"severity" | "time">("severity");
  const [source, setSource] = useState<"all" | "rule" | "llm">("all");
  const [status, setStatus] = useState<Record<string, Status>>({});
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => {
    // Saved review status lives in the browser; read it after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setStatus(JSON.parse(window.localStorage.getItem(`rakshak.status.${scenario}`) || "{}"));
    const fromHash = () => window.location.hash.slice(1) && setSel(window.location.hash.slice(1));
    fromHash();
    window.addEventListener("hashchange", fromHash);
    return () => window.removeEventListener("hashchange", fromHash);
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
  const current = list.find((a) => a.alert_id === sel) || list[0];

  // j / k move through the list, like a mail client.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, select, textarea") || !current) return;
      const i = list.indexOf(current);
      if (e.key === "j" && i + 1 < list.length) setSel(list[i + 1].alert_id);
      if (e.key === "k" && i > 0) setSel(list[i - 1].alert_id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [list, current]);

  if (!alerts) return <Loading />;

  return (
    <div>
      <PageTitle eyebrow={`${alerts.length} raised · j / k to move`} title="Alerts">
        <div className="flex flex-wrap gap-2">
          <select className="input" value={sort} onChange={(e) => setSort(e.target.value as "severity" | "time")} aria-label="Sort">
            <option value="severity">By severity</option>
            <option value="time">By time</option>
          </select>
          <select className="input" value={source} onChange={(e) => setSource(e.target.value as "all")} aria-label="Source">
            <option value="all">Rules + LLM</option>
            <option value="rule">Rules only</option>
            <option value="llm">LLM reasoner only</option>
          </select>
        </div>
      </PageTitle>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <ul className="card divide-y divide-line self-start overflow-hidden" role="listbox" aria-label="Alerts">
          {list.map((a) => {
            const st = status[a.alert_id] || "open";
            const steps = (a.thread || []).filter((s) => s.step !== "raised").length;
            return (
              <li key={a.alert_id} role="option" aria-selected={a.alert_id === current?.alert_id}>
                <button onClick={() => setSel(a.alert_id)}
                  className={`block w-full px-3 py-2.5 text-left hover:bg-surface-2 ${a.alert_id === current?.alert_id ? "bg-surface-2 shadow-[inset_2px_0_0_var(--brand)]" : ""} ${st !== "open" ? "opacity-50" : ""}`}>
                  <div className="flex items-center gap-2">
                    <SeverityBadge s={a.severity} />
                    <span className="mono text-[11px] text-muted">{steps > 0 ? `started ${hhmm(a.sec)}` : hhmm(a.sec)}</span>
                    {a.source === "llm" && <span className="mono text-[10px] text-brand">LLM</span>}
                    {steps > 0 && <span className="mono text-[10px] text-info">+{steps} step{steps > 1 ? "s" : ""}</span>}
                  </div>
                  <p className="mt-1 text-sm">{a.message}</p>
                </button>
              </li>
            );
          })}
        </ul>

        {current && <Detail a={current} extras={extras} status={status[current.alert_id] || "open"} mark={mark}
          linked={alerts.find((x) => x.alert_id === current.linked_to)} onLinked={setSel} />}
      </div>

      {extras && extras.decisions.length > 0 && (
        <section className="mt-10">
          <div className="eyebrow">Not alerted, on purpose ({extras.decisions.length})</div>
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

function Detail({ a, extras, status, mark, linked, onLinked }: {
  a: Alert; extras?: Extras | null; status: Status; mark: (id: string, s: Status) => void; linked?: Alert; onLinked: (id: string) => void;
}) {
  const actions = extras?.actions.filter((x) => x.alert_id === a.alert_id) || [];
  const thread = a.thread?.length ? a.thread : [{ ts: a.ts, sec: a.sec, step: "raised", kind: a.kind, severity: a.severity, text: a.message, by: a.rule_id }];
  const legacy = a.source === "llm" && !a.reasoning
    ? extras?.reasoner_trace.flatMap((t) => (t.raw || []).map((r) => ({ ...r, model: t.model }))).find((r) => r.message === a.message)
    : null;
  return (
    <article className="card self-start p-5" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge s={a.severity} />
        <SourceBadge source={a.source} confidence={a.source === "llm" ? a.confidence : undefined} />
        <span className="mono text-[11px] text-muted">{a.alert_id} · {(a.thread || []).length > 1 ? `started ${hhmm(a.sec)}` : hhmm(a.sec)} · {a.category} · {zoneName(a.zone)}</span>
        {status !== "open" && <span className="mono text-[11px] text-ok uppercase">{status.replace("_", " ")}</span>}
      </div>
      <h2 className="mt-3 text-xl">{a.message}</h2>
      {a.recommendation && <p className="mt-2 text-sm text-text-2"><span className="eyebrow mr-2">Recommended</span>{a.recommendation}</p>}
      {actions.map((x, i) => <p key={i} className="mono mt-1 text-xs text-info">↳ {x.text}</p>)}
      {linked && (
        <p className="mt-2 text-sm text-text-2">
          Linked to <button className="text-brand hover:underline" onClick={() => onLinked(linked.alert_id)}>{linked.alert_id}: {linked.message}</button>
        </p>
      )}

      <div className="eyebrow mt-5">Incident thread</div>
      <ol className="mt-2 border-l border-line pl-4">
        {thread.map((s, i) => (
          <li key={i} className="relative pb-3">
            <span className="absolute top-1.5 -left-[21px] h-2 w-2 rounded-full bg-brand" aria-hidden />
            <div className="mono text-[11px] text-muted">{hhmm(s.sec)} · {STEP_LABEL[s.step] || s.step}{s.by ? ` · ${s.by}` : ""}</div>
            <p className="text-sm">{s.text}</p>
            {s.reasoning && <p className="mt-0.5 text-xs text-text-2">{s.reasoning}</p>}
            {s.frame_id && <div className="mt-1"><FrameChip id={s.frame_id} /></div>}
          </li>
        ))}
      </ol>

      <div className="eyebrow mt-3">Why</div>
      <div className="mt-2 text-sm text-text-2">
        {a.source === "rule" ? (
          <p>Rule <span className="mono text-brand">{a.rule_id}</span> matched an event. Rules are auditable and the LLM cannot override them.</p>
        ) : (
          <>
            <p>{a.reasoning || legacy?.reasoning || "Raised by the LLM reasoner."}</p>
            <p className="mono mt-1 text-[11px] text-muted">
              {[a.model || legacy?.model, a.prompt_version && `prompt ${a.prompt_version}`, a.trigger ? `trigger: ${a.trigger}` : "at patrol end"]
                .filter(Boolean).join(" · ")}
            </p>
          </>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-1.5">
        <span className="eyebrow mr-1">Evidence</span>
        {a.evidence_frame_ids.slice(0, 10).map((id) => <FrameChip key={id} id={id} />)}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "acked")}>Acknowledge</button>
        <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "false_positive")}>False positive</button>
        <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "dismissed")}>Dismiss</button>
        {status !== "open" && <button className="btn btn-ghost" onClick={() => mark(a.alert_id, "open")}>Reopen</button>}
      </div>
    </article>
  );
}
