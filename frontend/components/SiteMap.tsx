"use client";

import { useEffect, useState } from "react";

interface Zone {
  id: string;
  name: string;
  polygons: number[][][];
}
interface Site {
  zones: Zone[];
  buildings: { name: string; polygon: number[][] }[];
  dock: { x: number; y: number };
  geofence: number[][];
}

let sitePromise: Promise<Site> | null = null;
export function useSite() {
  const [site, setSite] = useState<Site | null>(null);
  useEffect(() => {
    sitePromise ??= fetch("/snapshot/site.json").then((r) => r.json());
    sitePromise.then(setSite);
  }, []);
  return site;
}

const H = 90;
const pts = (poly: number[][]) => poly.map(([x, y]) => `${x},${H - y}`).join(" ");

export function centroid(site: Site, zoneId: string): [number, number] | null {
  const z = site.zones.find((z) => z.id === zoneId);
  if (!z) return null;
  const p = z.polygons[0];
  return [p.reduce((a, q) => a + q[0], 0) / p.length, p.reduce((a, q) => a + q[1], 0) / p.length];
}

export interface Pin {
  id: string;
  zone: string;
  label: string;
  tone: "known" | "unknown" | "alert" | "animal";
  stale?: boolean; // last seen a while ago: drawn fainter
}

export default function SiteMap({
  activeZone,
  drone,
  path,
  pins,
  alertZones = [],
  onZoneClick,
  glideMs = 400,
}: {
  activeZone?: string;
  drone?: { x: number; y: number; h: number } | null;
  path?: [number, number][];
  pins?: Pin[];
  alertZones?: string[];
  onZoneClick?: (z: string) => void;
  glideMs?: number; // how long the drone takes to move to its next position
}) {
  const site = useSite();
  if (!site) return <div className="aspect-[4/3] w-full animate-pulse rounded bg-surface-2" />;
  const pinOffsets: Record<string, number> = {};

  return (
    <svg viewBox="-4 -4 128 98" className="w-full" role="img" aria-label="Site plan of Maple Residence with drone position">
      <defs>
        <pattern id="grid" width="10" height="10" patternUnits="userSpaceOnUse">
          <path d="M10 0H0V10" fill="none" stroke="#2a2a2a" strokeWidth="0.2" />
        </pattern>
      </defs>
      <rect x="0" y="0" width="120" height="90" fill="url(#grid)" />
      <polygon points={pts(site.geofence)} fill="none" stroke="#555" strokeDasharray="1.5 1" strokeWidth="0.3" />
      {site.zones.map((z) =>
        z.polygons.map((p, i) => {
          const active = z.id === activeZone;
          const alerting = alertZones.includes(z.id);
          return (
            <polygon
              key={z.id + i}
              points={pts(p)}
              onClick={() => onZoneClick?.(z.id)}
              className={onZoneClick ? "cursor-pointer" : ""}
              fill={active ? "rgba(217,91,40,0.28)" : alerting ? "rgba(239,68,68,0.14)" : z.id === "street" ? "#202020" : "rgba(255,255,255,0.035)"}
              stroke={active ? "#d95b28" : alerting ? "#ef4444" : "#3d3d3d"}
              strokeWidth={active ? 0.6 : 0.3}
            >
              <title>{z.name}</title>
            </polygon>
          );
        }),
      )}
      {site.buildings.map((b) => (
        <g key={b.name}>
          <polygon points={pts(b.polygon)} fill="#2e2e2e" stroke="#4a4a4a" strokeWidth="0.4" />
          <text x={46} y={H - 64} fontSize="3" fill="#777" textAnchor="middle" className="mono">
            HOUSE
          </text>
        </g>
      ))}
      {site.zones
        .filter((z) => !z.id.startsWith("perimeter"))
        .map((z) => {
          const c = centroid(site, z.id)!;
          return (
            <text key={z.id} x={c[0]} y={H - c[1] + (z.id === "main_gate" ? 0.8 : z.id === "dock" ? 5 : 0)} fontSize="2.2" fill="#8a8a8a" textAnchor="middle" className="mono" style={{ textTransform: "uppercase", letterSpacing: "0.1em" }}>
              {z.name}
            </text>
          );
        })}
      <rect x={site.dock.x - 2} y={H - site.dock.y - 2} width="4" height="4" fill="none" stroke="#1193d4" strokeWidth="0.4" />

      {/* Trail of the current mission only, fading out behind the drone. */}
      {path?.slice(1).map(([x, y], i) => (
        <line key={i} x1={path[i][0]} y1={H - path[i][1]} x2={x} y2={H - y} stroke="#d95b28" strokeWidth="0.45" strokeOpacity={0.08 + (0.6 * (i + 1)) / path.length} strokeLinecap="round" />
      ))}

      {alertZones.map((z) => {
        const c = centroid(site, z);
        return c ? <circle key={z} className="pulse-ring" cx={c[0]} cy={H - c[1]} r="4" fill="none" stroke="#ef4444" strokeWidth="0.5" /> : null;
      })}

      {pins?.map((p) => {
        const c = centroid(site, p.zone);
        if (!c) return null;
        // Pins in one zone stack upwards above the zone name, so labels never overlap it or each other.
        const k = (pinOffsets[p.zone] = (pinOffsets[p.zone] ?? -1) + 1);
        const x = c[0] - 4;
        const y = H - c[1] - 3.4 - k * 3;
        const color = p.tone === "alert" ? "#ef4444" : p.tone === "known" ? "#10b981" : p.tone === "animal" ? "#1193d4" : "#f2c202";
        return (
          <g key={p.id} opacity={p.stale ? 0.45 : 1}>
            <circle cx={x} cy={y} r="1.3" fill={color} />
            <text x={x + 1.8} y={y + 0.9} fontSize="2.2" fill={color} className="mono">
              {p.id}
            </text>
            <title>{p.label}</title>
          </g>
        );
      })}

      {drone && <Drone x={drone.x} y={H - drone.y} h={drone.h} glideMs={glideMs} docked={Math.hypot(drone.x - site.dock.x, drone.y - site.dock.y) < 1.5} />}
    </svg>
  );
}

const ROTORS = [[-2.4, -2.4], [2.4, -2.4], [-2.4, 2.4], [2.4, 2.4]];
const REACH = 17.3; // metres from the drone to the centre of what the camera sees

// A quadcopter seen from above. Position and heading glide between telemetry points; the rotors spin,
// the camera cone sweeps a little, and on the dock the drone sits still with the cone off.
function Drone({ x, y, h, docked, glideMs }: { x: number; y: number; h: number; docked: boolean; glideMs: number }) {
  // Keep the angle continuous, so 359 -> 1 turns 2 degrees and not all the way back.
  const [turn, setTurn] = useState(h);
  const delta = ((((h - turn) % 360) + 540) % 360) - 180;
  if (Math.abs(delta) > 0.01) setTurn(turn + delta);
  const glide = { transition: `transform ${glideMs}ms linear` };
  return (
    <g style={{ transform: `translate(${x}px, ${y}px)`, ...glide }} className="drone" data-docked={docked}>
      <g style={{ transform: `rotate(${turn}deg)`, ...glide }}>
        {!docked && (
          <g className="drone-cone">
            <polygon points={`0,0 -5,${-REACH} 5,${-REACH}`} fill="rgba(217,91,40,0.16)" stroke="#d95b28" strokeOpacity="0.55" strokeWidth="0.25" />
            <line x1="-5" x2="5" y1={-REACH} y2={-REACH} stroke="#d95b28" strokeWidth="0.5" className="drone-scan" />
          </g>
        )}
        <g className="drone-body">
          <path d="M-2.4,-2.4L2.4,2.4M2.4,-2.4L-2.4,2.4" stroke="#d8d8d8" strokeWidth="0.55" strokeLinecap="round" />
          {ROTORS.map(([rx, ry]) => (
            <g key={`${rx},${ry}`} transform={`translate(${rx} ${ry})`}>
              <circle r="1.45" fill="rgba(255,255,255,0.08)" stroke="#8a8a8a" strokeWidth="0.15" />
              <line x1="-1.35" x2="1.35" y1="0" y2="0" stroke="#fff" strokeWidth="0.28" strokeLinecap="round" className={docked ? "" : "rotor"} />
            </g>
          ))}
          <rect x="-1.3" y="-1.5" width="2.6" height="3" rx="0.9" fill="#d95b28" stroke="#fff" strokeWidth="0.25" />
          <circle cy="-1.5" r="0.55" fill="#111" stroke="#fff" strokeWidth="0.18" />
          <circle cy="0.6" r="0.35" fill={docked ? "#10b981" : "#ef4444"} className="drone-led" />
        </g>
      </g>
    </g>
  );
}
