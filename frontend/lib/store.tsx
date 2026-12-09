"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { checkHealth, getData, onStatus } from "./api";
import type { Scenario, TFrame } from "./types";

interface Store {
  scenario: string;
  setScenario: (s: string) => void;
  scenarios: Scenario[];
  live: boolean | null;
  openFrame: (id: string | null) => void;
  frameId: string | null;
}

const Ctx = createContext<Store | null>(null);

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [scenario, setScenarioState] = useState("day1");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [live, setLive] = useState<boolean | null>(null);
  const [frameId, setFrameId] = useState<string | null>(null);

  useEffect(() => {
    const saved = window.localStorage.getItem("rakshak.scenario");
    // The server render cannot see localStorage, so the saved choice is applied after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved) setScenarioState(saved);
    const off = onStatus(setLive);
    checkHealth();
    getData<Scenario[]>("/api/scenarios", "scenarios.json").then(setScenarios).catch(() => {});
    return off;
  }, []);

  const setScenario = useCallback((s: string) => {
    setScenarioState(s);
    window.localStorage.setItem("rakshak.scenario", s);
  }, []);

  const value = useMemo(
    () => ({ scenario, setScenario, scenarios, live, openFrame: setFrameId, frameId }),
    [scenario, setScenario, scenarios, live, frameId],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useStore() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useStore outside provider");
  return v;
}

/** Load a dataset for the current scenario with API -> snapshot fallback. */
export function useScenarioData<T>(name: string, apiPath?: string) {
  const { scenario } = useStore();
  const key = `${scenario}/${name}`;
  // Results are stored with the key they belong to, so switching scenario shows "loading"
  // straight away instead of the previous day's data.
  const [result, setResult] = useState<{ key: string; data?: T; error?: string } | null>(null);
  useEffect(() => {
    let alive = true;
    getData<T>(apiPath ? apiPath.replace("{s}", scenario) : `/api/${scenario}/${name}`, `${scenario}/${name}.json`)
      .then((data) => alive && setResult({ key, data }))
      .catch((e) => alive && setResult({ key, error: String(e.message || e) }));
    return () => {
      alive = false;
    };
  }, [key, scenario, name, apiPath]);
  const current = result?.key === key ? result : null;
  return { data: current?.data ?? null, error: current?.error ?? null, scenario };
}

export function useTimeline() {
  return useScenarioData<TFrame[]>("timeline");
}
