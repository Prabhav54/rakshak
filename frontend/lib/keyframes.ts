// Picks the keyframes of an uploaded video in the browser, so only stills leave the machine.
// The clip is cut into equal segments and each segment gives its keyframe as soon as it has been
// scanned: the frame where the picture changed most (something walked in, a flame, a door opening),
// so nothing long goes unseen and frames can be analysed while the rest is still being read.

export interface Keyframe {
  t: number;
  image: string; // JPEG data URL
}

export const MAX_KEYFRAMES = 16;
const PER_SEGMENT = 3; // candidates looked at per segment

function once(el: HTMLVideoElement, event: string, ms = 15000) {
  return new Promise<void>((ok, fail) => {
    const done = (err?: Error) => {
      clearTimeout(timer);
      el.removeEventListener(event, good);
      el.removeEventListener("error", bad);
      if (err) fail(err);
      else ok();
    };
    const good = () => done();
    const bad = () => done(new Error("This browser cannot play that file. Use an MP4 (H.264) or WebM video."));
    const timer = setTimeout(() => done(new Error("Reading the video took too long. Try a shorter or smaller file.")), ms);
    el.addEventListener(event, good);
    el.addEventListener("error", bad);
  });
}

async function seek(v: HTMLVideoElement, t: number) {
  const seeked = once(v, "seeked");
  v.currentTime = t;
  await seeked;
}

export async function openVideo(url: string) {
  const v = document.createElement("video");
  v.muted = true;
  v.playsInline = true;
  v.preload = "auto";
  const loaded = once(v, "loadeddata");
  v.src = url;
  await loaded;
  // Some recorded WebM files report no duration until you seek past the end.
  if (!Number.isFinite(v.duration)) await seek(v, 1e7);
  const duration = Number.isFinite(v.duration) ? v.duration : v.currentTime;
  if (!duration || !v.videoWidth) throw new Error("No picture found in that file.");
  return { v, duration };
}

/** Yields keyframes in time order, one per segment, as soon as each segment is read. */
export async function* streamKeyframes(v: HTMLVideoElement, duration: number, stop: () => boolean): AsyncGenerator<Keyframe> {
  const segments = Math.max(1, Math.min(MAX_KEYFRAMES, Math.ceil(duration / 0.75)));
  const small = document.createElement("canvas");
  small.width = 64;
  small.height = 36;
  const sctx = small.getContext("2d", { willReadFrequently: true })!;
  const scale = Math.min(1, 640 / Math.max(v.videoWidth, v.videoHeight));
  const big = document.createElement("canvas");
  big.width = Math.round(v.videoWidth * scale);
  big.height = Math.round(v.videoHeight * scale);
  const bctx = big.getContext("2d")!;
  let prev: Uint8ClampedArray | null = null;
  try {
    for (let s = 0; s < segments; s++) {
      if (stop()) return;
      const from = (s * duration) / segments;
      const len = duration / segments;
      let best = { t: Math.min(duration - 0.05, from + len / 2), change: -1 };
      for (let k = 0; k < PER_SEGMENT; k++) {
        const t = Math.min(duration - 0.05, from + ((k + 0.5) * len) / PER_SEGMENT);
        await seek(v, Math.max(0, t));
        sctx.drawImage(v, 0, 0, 64, 36);
        const px = sctx.getImageData(0, 0, 64, 36).data;
        let diff = 0;
        if (prev) for (let i = 0; i < px.length; i += 4) diff += Math.abs(px[i] + px[i + 1] + px[i + 2] - prev[i] - prev[i + 1] - prev[i + 2]);
        if (diff > best.change) best = { t, change: diff };
        prev = px;
      }
      await seek(v, Math.max(0, best.t));
      bctx.drawImage(v, 0, 0, big.width, big.height);
      yield { t: Number(best.t.toFixed(2)), image: big.toDataURL("image/jpeg", 0.65) };
    }
  } finally {
    v.removeAttribute("src");
    v.load();
  }
}
