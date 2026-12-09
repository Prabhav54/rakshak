"use client";

import { useEffect, useState } from "react";
import { Kpi, Loading, PageTitle } from "@/components/ui";
import { getData, mediaUrl } from "@/lib/api";

interface VideoFrame {
  frame_id: string;
  t: number;
  img: string;
  sent_to_vlm: boolean;
  reason: string;
  description?: string;
  objects?: string;
  detr?: Record<string, number>;
}
interface VideoData {
  name: string;
  source: string;
  duration_s: number;
  frames: VideoFrame[];
  summary?: { one_sentence: string; summary: string; objects: string[]; model: string };
  stats: { extracted: number; sent_to_vlm: number; calls_saved_pct: number; vlm_model?: string };
}

export default function VideoPage() {
  const [v, setV] = useState<VideoData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [onlySent, setOnlySent] = useState(true);
  useEffect(() => {
    getData<VideoData>("/api/video", "video.json").then(setV).catch((e) => setErr(String(e.message || e)));
  }, []);
  if (err) return <p className="text-muted">The real-video run is not in this build yet.</p>;
  if (!v) return <Loading />;
  const shown = v.frames.filter((f) => !onlySent || f.sent_to_vlm);

  return (
    <div>
      <PageTitle eyebrow="Real footage · vision model path" title="Same agent," accent="real pixels" />
      <p className="-mt-2 mb-6 max-w-3xl text-sm text-text-2">
        To show the pipeline is not tied to scripted text, a real residential drone clip goes through it. Frames are pulled at 1 fps.
        A cheap cascade (pixel difference, then DETR object counts, then CLIP image distance) decides which frames are new enough to
        send to the vision model. Everything else reuses the last description. Source: {v.source}.
      </p>

      {v.summary && (
        <div className="card mb-6 border-brand/50 p-5">
          <div className="eyebrow">One-sentence video summary · {v.summary.model}</div>
          <p className="mt-2 text-xl">{v.summary.one_sentence}</p>
          <p className="mt-3 text-sm text-text-2">{v.summary.summary}</p>
          {v.summary.objects?.length > 0 && <p className="mono mt-3 text-xs text-muted">objects: {v.summary.objects.join(", ")}</p>}
        </div>
      )}

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label="Duration" value={`${Math.round(v.duration_s)}s`} />
        <Kpi label="Frames extracted" value={v.stats.extracted} />
        <Kpi label="Sent to VLM" value={v.stats.sent_to_vlm} />
        <Kpi label="Calls saved" value={`${v.stats.calls_saved_pct}%`} hint="Share of frames the cascade answered without calling the vision model" />
      </div>

      <label className="mono mb-4 flex items-center gap-2 text-xs text-text-2">
        <input type="checkbox" checked={onlySent} onChange={(e) => setOnlySent(e.target.checked)} />
        only frames sent to the vision model
      </label>

      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {shown.map((f) => (
          <li key={f.frame_id} className="card overflow-hidden">
            <img src={mediaUrl(f.img) || ""} alt={f.description || f.frame_id} loading="lazy" className="aspect-video w-full object-cover" />
            <div className="p-3">
              <div className="mono flex justify-between text-[11px] text-muted">
                <span>{f.frame_id} · t={f.t}s</span>
                <span className={f.sent_to_vlm ? "text-brand" : ""}>{f.sent_to_vlm ? "VLM" : "reused"}</span>
              </div>
              {f.description && <p className="mt-1.5 text-sm">{f.description}</p>}
              <p className="mono mt-1.5 text-[11px] text-muted">{f.reason}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
