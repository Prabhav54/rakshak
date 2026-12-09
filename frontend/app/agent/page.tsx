"use client";

import { useEffect, useRef, useState } from "react";
import { FrameChip, PageTitle } from "@/components/ui";
import { Markdown } from "@/components/Markdown";
import { API, live } from "@/lib/api";
import { useStore } from "@/lib/store";

interface Step {
  step: number;
  type: string;
  tool?: string;
  note?: string;
  args?: Record<string, string>;
  result?: string;
  latency_ms?: number;
  llm_latency_ms?: number;
}
interface Answer {
  question: string;
  answer: string;
  citations: { frame_id: string; time: string; zone: string; description: string }[];
  removed_citations?: string[];
  trace: Step[];
  model: string | null;
  tokens?: { in?: number; out?: number };
  latency_ms?: number;
  cached?: boolean;
}
interface Turn {
  q: string;
  a?: Answer;
  error?: string;
}

const norm = (q: string) => q.toLowerCase().replace(/[^a-z0-9 ]/g, "").trim();

export default function AgentPage() {
  const { scenario } = useStore();
  return <Chat key={scenario} />;
}

function Chat() {
  const { scenario, live: isLive } = useStore();
  const [cache, setCache] = useState<Record<string, Answer>>({});
  const [questions, setQuestions] = useState<Record<string, string[]>>({});
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetch("/snapshot/agent_cache.json").then((r) => (r.ok ? r.json() : {})).then(setCache).catch(() => {});
    fetch("/snapshot/agent_questions.json").then((r) => (r.ok ? r.json() : {})).then(setQuestions).catch(() => {});
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setQ("");
    const cached = cache[`${scenario}|${norm(question)}`];
    const history = turns.filter((t) => t.a).slice(-3).flatMap((t) => [
      { role: "user", text: t.q },
      { role: "model", text: t.a!.answer },
    ]);
    if (cached && !history.length) {
      setTurns((t) => [...t, { q: question, a: { ...cached, cached: true } }]);
      return;
    }
    setTurns((t) => [...t, { q: question }]);
    setBusy(true);
    try {
      const a = await live<Answer>("/api/ask", { scenario, question, history });
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, a } : x)));
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: cached ? undefined : msg, a: cached ? { ...cached, cached: true } : undefined } : x)));
    } finally {
      setBusy(false);
    }
  }

  const suggested = questions[scenario] || [];
  return (
    <div className="mx-auto max-w-4xl">
      <PageTitle eyebrow="Analyst agent · Gemini function calling over the index" title="Ask about" accent="the day" />
      <p className="-mt-2 mb-5 text-sm text-text-2">
        The agent answers by calling tools (index search, entity history, timeline, summaries, alert explanations, a simulated
        verification flight) and must cite frame ids. Citations are checked against the index; anything it makes up is removed.
        {!API || isLive === false ? " The live API is offline right now, so the suggested questions below answer from cache." : ""}
      </p>

      <div className="mb-5 flex flex-wrap gap-2">
        {suggested.map((s) => (
          <button key={s} onClick={() => ask(s)} className="rounded-sm border border-line px-2.5 py-1.5 text-left text-sm text-text-2 hover:border-brand hover:text-brand">
            {s}
          </button>
        ))}
      </div>

      <div className="space-y-6">
        {turns.map((t, i) => (
          <div key={i} className="space-y-3">
            <div className="ml-auto max-w-[80%] rounded border border-line bg-surface-2 px-4 py-2.5 text-right">{t.q}</div>
            {t.error && <div className="card border-warn/50 p-4 text-sm text-warn">{t.error}</div>}
            {!t.a && !t.error && <div className="mono text-xs text-muted">THINKING… calling tools</div>}
            {t.a && <AnswerCard a={t.a} />}
          </div>
        ))}
        <div ref={bottom} />
      </div>

      <form
        className="sticky bottom-4 mt-8 flex gap-2 rounded border border-line bg-bg/95 p-2 backdrop-blur"
        onSubmit={(e) => {
          e.preventDefault();
          ask(q);
        }}
      >
        <input className="input flex-1 text-base" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Was anyone at the porch after the delivery?" aria-label="Your question" />
        <button className="btn" disabled={busy || !q.trim()}>
          Ask
        </button>
      </form>
    </div>
  );
}

function AnswerCard({ a }: { a: Answer }) {
  const [showTrace, setShowTrace] = useState(false);
  const tools = a.trace.filter((s) => s.type === "tool");
  return (
    <div className="card p-4">
      <Markdown text={a.answer} />
      {a.citations.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="mono text-[11px] text-muted">CITED</span>
          {a.citations.map((c) => (
            <FrameChip key={c.frame_id} id={c.frame_id} />
          ))}
        </div>
      )}
      {!!a.removed_citations?.length && (
        <p className="mono mt-2 text-[11px] text-warn">Removed {a.removed_citations.length} citation(s) that were not in the index.</p>
      )}
      <div className="mono mt-3 flex flex-wrap items-center gap-3 text-[11px] text-muted">
        <span>{a.cached ? "cached answer" : "live"}</span>
        <span>model {a.model}</span>
        <span>{tools.length} tool calls</span>
        {a.latency_ms ? <span>{(a.latency_ms / 1000).toFixed(1)} s</span> : null}
        {a.tokens?.in ? <span>{a.tokens.in + (a.tokens.out || 0)} tokens</span> : null}
        <button className="text-brand hover:underline" onClick={() => setShowTrace((v) => !v)} aria-expanded={showTrace}>
          {showTrace ? "hide reasoning trace" : "show reasoning trace"}
        </button>
      </div>
      {showTrace && (
        <ol className="mt-3 space-y-2 border-l border-line pl-4">
          {a.trace.map((s, i) => (
            <li key={i} className="mono text-xs">
              <span className="text-muted">step {s.step}</span>{" "}
              {s.type === "tool" ? (
                <>
                  <span className="text-brand">{s.tool}</span>({JSON.stringify(s.args)}) <span className="text-muted">{s.latency_ms} ms</span>
                  <div className="mt-1 break-all text-text-2">→ {s.result}</div>
                </>
              ) : s.type === "retry" ? (
                <span className="text-warn">{s.note}</span>
              ) : (
                <span className="text-ok">answer</span>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
