"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { useStore } from "@/lib/store";
import CommandPalette from "./CommandPalette";
import FrameDrawer from "./FrameDrawer";

const NAV = [
  ["/", "Mission control"],
  ["/alerts", "Alerts"],
  ["/log", "Activity log"],
  ["/frames", "Frame index"],
  ["/entities", "Memory"],
  ["/agent", "Ask the agent"],
  ["/rules", "Rules"],
  ["/evaluation", "Evaluation"],
  ["/video", "Real video"],
  ["/try", "Try it"],
  ["/how", "How it works"],
];

const LABELS: Record<string, string> = { day1: "Day 1 · 8 Dec", day2: "Day 2 · 9 Dec", day3: "Day 3 · held out", video_oakpark: "Oak Park clip", video_bay: "Warehouse clip" };

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { scenario, setScenario, scenarios, live } = useStore();
  const [navOpen, setNavOpen] = useState(false);
  const current = scenarios.find((s) => s.id === scenario);
  const days = scenarios.filter((s) => s.id.startsWith("day"));

  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-brand focus:p-2">
        Skip to content
      </a>
      <nav
        aria-label="Main"
        className={`${navOpen ? "fixed inset-y-0 left-0 z-40 flex" : "hidden"} w-56 shrink-0 flex-col border-r border-line bg-bg/95 lg:sticky lg:top-0 lg:flex lg:h-screen`}
      >
        <Link href="/" className="block border-b border-line px-5 py-5" onClick={() => setNavOpen(false)}>
          <div className="mono text-xl font-semibold tracking-[0.2em]">RAKSHAK</div>
          <div className="mono mt-1 text-[10px] tracking-[0.14em] text-muted">DRONE SECURITY ANALYST</div>
        </Link>
        <ul className="flex-1 space-y-0.5 overflow-y-auto p-3">
          {NAV.map(([href, label]) => {
            const active = href === "/" ? path === "/" : path.startsWith(href);
            return (
              <li key={href}>
                <Link
                  href={href}
                  onClick={() => setNavOpen(false)}
                  aria-current={active ? "page" : undefined}
                  className={`block rounded-sm border-l-2 px-3 py-2 text-sm ${active ? "border-brand bg-brand-tint text-text" : "border-transparent text-text-2 hover:bg-surface"}`}
                >
                  {label}
                </Link>
              </li>
            );
          })}
        </ul>
        <div className="border-t border-line p-4 text-[11px] text-muted">
          Built by Prabhav Khare
          <br />
          FlytBase Agentic AI assignment
        </div>
      </nav>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-line bg-bg/90 backdrop-blur">
          <div className="flex flex-wrap items-center gap-3 px-5 py-3">
            <button className="btn btn-ghost lg:hidden" onClick={() => setNavOpen((v) => !v)} aria-expanded={navOpen}>
              Menu
            </button>
            <div className="flex items-center gap-1 rounded-sm border border-line p-0.5" role="group" aria-label="Scenario">
              {(days.length ? days : [{ id: "day1" }, { id: "day2" }]).map((s) => (
                <button
                  key={s.id}
                  onClick={() => setScenario(s.id)}
                  aria-pressed={scenario === s.id}
                  className={`mono rounded-sm px-3 py-1.5 text-[11px] tracking-wider ${scenario === s.id ? "bg-brand text-white" : "text-text-2 hover:bg-surface"}`}
                >
                  {LABELS[s.id] || s.id}
                </button>
              ))}
            </div>
            <p className="hidden min-w-0 flex-1 truncate text-sm text-text-2 md:block" title={current?.one_sentence}>
              {current?.one_sentence}
            </p>
            <kbd className="mono ml-auto hidden rounded-sm border border-line px-1.5 py-0.5 text-[10px] text-muted md:inline" title="Command palette">Ctrl K</kbd>
            <div
              className="mono flex items-center gap-2 text-[11px] tracking-wider text-muted"
              title={live ? "Live API connected: agent and rule compiler call Gemini" : "Offline snapshot: precomputed data, cached agent answers"}
            >
              <span className={`inline-block h-2 w-2 rounded-full ${live ? "bg-ok" : live === false ? "bg-warn" : "bg-muted-2"}`} aria-hidden />
              {live ? "LIVE API" : live === false ? "OFFLINE SNAPSHOT" : "CONNECTING"}
            </div>
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-[1400px] flex-1 px-5 py-6">
          {children}
        </main>
        <Footer />
      </div>
      <FrameDrawer />
      <CommandPalette nav={NAV} />
    </div>
  );
}

function Footer() {
  return (
    <footer className="mono flex flex-wrap items-center justify-between gap-2 border-t border-line px-5 py-3 text-[11px] text-muted">
      <span>RAKSHAK · prototype by Prabhav Khare for the FlytBase Agentic AI Engineer assignment · not a FlytBase product</span>
      <span>
        Simulated property; real clips from Pexels and Wikimedia (<Link href="/video" className="hover:text-brand">sources</Link>)
      </span>
    </footer>
  );
}
