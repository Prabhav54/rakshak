export type Severity = "INFO" | "WARNING" | "CRITICAL" | "EMERGENCY";

export interface Alert {
  alert_id: string;
  ts: string;
  sec: number;
  kind: string;
  severity: Severity;
  category: string;
  source: "rule" | "llm";
  rule_id: string | null;
  zone: string | null;
  message: string;
  evidence_frame_ids: string[];
  entity_ids: string[];
  confidence: number;
  recommendation: string;
  model?: string | null;
  prompt_version?: string | null;
  reasoning?: string | null;
  trigger?: string | null;
  linked_to?: string | null;
  thread?: ThreadStep[];
}

export interface ThreadStep {
  ts: string;
  sec: number;
  step: "raised" | "escalated" | "verified" | "recommend" | "conflict" | string;
  kind: string;
  severity: Severity;
  text: string;
  by?: string | null;
  frame_id?: string;
  reasoning?: string;
}

export interface LogLine {
  ts: string;
  sec: number;
  text: string;
  entity_id: string | null;
  frame_id: string;
}

export interface Entity {
  entity_id: string;
  kind: string;
  label: string;
  name: string;
  signature: Record<string, string>;
  first_seen: string;
  last_seen: string;
  sightings: string[];
  zones_visited: string[];
  known: boolean;
  known_as: string | null;
  expected: string | null;
  entries: string[];
  exits: string[];
}

/** Compact frame used by the replay and the drawer. */
export interface TFrame {
  id: string;
  s: number;
  m: string;
  z: string;
  d: string;
  x: number | null;
  y: number | null;
  h: number;
  b: number;
  w: number;
  p: string;
  g: boolean;
  img?: string | null;
  o?: string; // objects text
  e?: string[]; // entity ids
}

export interface Scenario {
  id: string;
  date: string;
  frames_processed: number;
  one_sentence: string;
  use_reasoner: boolean;
  vlm_frames?: number;
  cascade_sent?: number;
  calls_saved_pct?: number;
  source?: string;
}

export interface Summaries {
  windows: { from: string; to: string; text: string; frame_ids: string[] }[];
  missions: { mission_id: string; from: string; to: string; text: string; by: string; alert_ids: string[] }[];
  day: { digest: string; one_sentence: string; model: string };
}

export interface Extras {
  actions: { ts: string; type: string; alert_id: string; text: string; mission_id?: string; zone?: string }[];
  decisions: { ts: string; rule_id: string; entity_id: string; zone: string; decision: string; reason: string }[];
  reasoner_trace: {
    mission_id: string;
    ts: string;
    ok: boolean;
    model?: string;
    latency_ms?: number;
    cached?: boolean;
    summary?: string;
    raw?: { kind: string; message: string; confidence: number; reasoning: string; evidence_frame_ids: string[] }[];
    dropped?: [string, string][];
    published?: string[];
    prompt_chars?: number;
  }[];
  meta: Record<string, unknown>;
}
