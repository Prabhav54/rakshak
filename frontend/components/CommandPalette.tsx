"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useScenarioData, useStore } from "@/lib/store";
import type { Alert, Entity } from "@/lib/types";

interface Item { group: string; label: string; hint?: string; keywords?: string; run: () => void }

// Ctrl/Cmd+K: jump to any page, alert or entity of the current day, or switch day.
export default function CommandPalette({ nav }: { nav: string[][] }) {
  const router = useRouter();
  const { scenarios, setScenario } = useStore();
  const { data: alerts } = useScenarioData<Alert[]>("alerts");
  const { data: entities } = useScenarioData<Entity[]>("entities");
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
        setQ("");
        setI(0);
      }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const go = (href: string) => () => router.push(href);
    return [
      ...nav.map(([href, label]) => ({ group: "Page", label, run: go(href) })),
      ...scenarios.filter((s) => s.id.startsWith("day")).map((s) => ({ group: "Day", label: `Switch to ${s.id}`, hint: s.date, run: () => setScenario(s.id) })),
      ...(alerts || []).map((a) => ({ group: "Alert", label: a.message, hint: a.severity, keywords: `${a.kind.replace(/_/g, " ")} ${a.alert_id}`, run: go(`/alerts#${a.alert_id}`) })),
      ...(entities || []).map((e) => ({ group: "Entity", label: `${e.entity_id} ${e.name}`, hint: e.kind, run: go("/entities") })),
    ];
  }, [nav, scenarios, alerts, entities, router, setScenario]);

  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = items.filter((it) => words.every((w) => `${it.group} ${it.label} ${it.hint || ""} ${it.keywords || ""}`.toLowerCase().includes(w))).slice(0, 12);
  if (!open) return null;
  const pick = (it?: Item) => {
    if (!it) return;
    setOpen(false);
    it.run();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-[12vh]" onClick={() => setOpen(false)}>
      <div role="dialog" aria-label="Command palette" className="card w-full max-w-xl overflow-hidden shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <input
          ref={input}
          value={q}
          onChange={(e) => { setQ(e.target.value); setI(0); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(shown.length - 1, x + 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            if (e.key === "Enter") pick(shown[i]);
          }}
          placeholder="Go to a page, alert or entity…"
          aria-label="Search commands"
          className="w-full border-b border-line bg-transparent px-4 py-3 text-sm outline-none"
        />
        <ul role="listbox" className="max-h-80 overflow-y-auto py-1 scroll-thin">
          {shown.length === 0 && <li className="px-4 py-3 text-sm text-muted">Nothing matches.</li>}
          {shown.map((it, k) => (
            <li key={`${it.group}${it.label}${k}`} role="option" aria-selected={k === i}>
              <button onMouseEnter={() => setI(k)} onClick={() => pick(it)}
                className={`flex w-full items-center gap-3 px-4 py-2 text-left text-sm ${k === i ? "bg-surface-2" : ""}`}>
                <span className="mono w-14 shrink-0 text-[10px] tracking-wider text-muted uppercase">{it.group}</span>
                <span className="min-w-0 flex-1 truncate">{it.label}</span>
                {it.hint && <span className="mono text-[10px] text-muted">{it.hint}</span>}
              </button>
            </li>
          ))}
        </ul>
        <div className="mono border-t border-line px-4 py-2 text-[10px] text-muted">↑ ↓ to move · enter to open · esc to close</div>
      </div>
    </div>
  );
}
