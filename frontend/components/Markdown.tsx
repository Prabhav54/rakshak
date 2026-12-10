"use client";

import { Fragment, type ReactNode } from "react";
import { FrameChip } from "@/components/ui";

// Agent answers use a small slice of Markdown: paragraphs, "-"/"*"/"1." lists, **bold**, *italic*,
// and frame ids in brackets. A full Markdown library would be overkill for that.
const FRAME = /\[?((?:day\d|video_\w+?)-[0-9A-Za-z_-]*\d)\]?/g;

type OnFrame = ((id: string) => void) | undefined;

function inline(text: string, onFrame?: OnFrame): ReactNode[] {
  const out: ReactNode[] = [];
  // Split on bold, italic and frame ids, keeping the matches.
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[?(?:day\d|video_\w+?)-[0-9A-Za-z_-]*\d\]?)/g);
  parts.forEach((p, i) => {
    if (!p) return;
    if (p.startsWith("**") && p.endsWith("**")) out.push(<strong key={i} className="text-text">{inline(p.slice(2, -2), onFrame)}</strong>);
    else if (p.startsWith("*") && p.endsWith("*") && p.length > 2) out.push(<em key={i}>{p.slice(1, -1)}</em>);
    else if (new RegExp(`^${FRAME.source}$`).test(p)) {
      const id = p.replace(/[[\]]/g, "");
      out.push(onFrame ? (
        <button key={i} onClick={() => onFrame(id)} className="mono rounded-sm border border-line bg-surface-2 px-1.5 py-0.5 text-[11px] text-text-2 hover:border-brand hover:text-brand">{id}</button>
      ) : <FrameChip key={i} id={id} />);
    }
    else out.push(<Fragment key={i}>{p}</Fragment>);
  });
  return out;
}

// onFrame: what a frame chip does when clicked (default: open the frame drawer).
export function Markdown({ text, onFrame }: { text: string; onFrame?: OnFrame }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: { text: string; depth: number }[] } | null = null;
  const flush = () => {
    if (!list) return;
    const Tag = list.ordered ? "ol" : "ul";
    blocks.push(
      <Tag key={blocks.length} className={`my-2 space-y-1 pl-5 ${list.ordered ? "list-decimal" : "list-disc"} marker:text-muted`}>
        {list.items.map((it, i) => (
          <li key={i} style={it.depth ? { marginLeft: `${it.depth * 1.25}rem` } : undefined}>
            {inline(it.text, onFrame)}
          </li>
        ))}
      </Tag>,
    );
    list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const depth = Math.min(2, Math.floor((raw.length - raw.trimStart().length) / 2));
    const bullet = line.match(/^[-*•]\s+(.*)/);
    const numbered = line.match(/^\d+[.)]\s+(.*)/);
    if (bullet || numbered) {
      const ordered = !!numbered;
      if (list && list.ordered !== ordered && !depth) flush();
      list = list || { ordered, items: [] };
      list.items.push({ text: (bullet || numbered)![1], depth });
      continue;
    }
    flush();
    if (!line) continue;
    const heading = line.match(/^#{1,4}\s+(.*)/);
    blocks.push(
      heading ? (
        <p key={blocks.length} className="mt-3 font-medium text-text">{inline(heading[1], onFrame)}</p>
      ) : (
        <p key={blocks.length} className="my-2">{inline(line, onFrame)}</p>
      ),
    );
  }
  flush();
  return <div className="leading-relaxed">{blocks}</div>;
}
