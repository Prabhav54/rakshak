// Picks the keyframes of an uploaded video in the browser, so only stills leave the machine.
// Half of the budget is spread evenly (nothing long goes unseen), the rest goes to the moments
// where the picture changed most (something walked in, a flame, a door opening).

export interface Keyframe {
  t: number;
  image: string; // JPEG data URL
}

export const MAX_KEYFRAMES = 16;
const MAX_CANDIDATES = 90;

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

export async function extractKeyframes(url: string, onProgress: (done: number, total: number) => void): Promise<{ frames: Keyframe[]; duration: number }> {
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

  const count = Math.max(1, Math.min(MAX_CANDIDATES, Math.ceil(duration * 2)));
  const times = Array.from({ length: count }, (_, i) => Math.min(duration - 0.05, (i + 0.5) * (duration / count)));
  const small = document.createElement("canvas");
  small.width = 64;
  small.height = 36;
  const sctx = small.getContext("2d", { willReadFrequently: true })!;
  const change: number[] = [];
  let prev: Uint8ClampedArray | null = null;
  for (let i = 0; i < times.length; i++) {
    await seek(v, Math.max(0, times[i]));
    sctx.drawImage(v, 0, 0, 64, 36);
    const px = sctx.getImageData(0, 0, 64, 36).data;
    let diff = 0;
    if (prev) for (let k = 0; k < px.length; k += 4) diff += Math.abs(px[k] + px[k + 1] + px[k + 2] - prev[k] - prev[k + 1] - prev[k + 2]);
    change.push(diff / (64 * 36 * 3 * 255));
    prev = px;
    onProgress(i + 1, times.length);
  }

  const pick = new Set<number>();
  const even = Math.min(count, MAX_KEYFRAMES / 2);
  for (let k = 0; k < even; k++) pick.add(Math.round((k * (count - 1)) / Math.max(1, even - 1)));
  for (const i of times.map((_, i) => i).sort((a, b) => change[b] - change[a])) {
    if (pick.size >= Math.min(count, MAX_KEYFRAMES)) break;
    pick.add(i);
  }

  const scale = Math.min(1, 640 / Math.max(v.videoWidth, v.videoHeight));
  const big = document.createElement("canvas");
  big.width = Math.round(v.videoWidth * scale);
  big.height = Math.round(v.videoHeight * scale);
  const bctx = big.getContext("2d")!;
  const frames: Keyframe[] = [];
  for (const i of [...pick].sort((a, b) => a - b)) {
    await seek(v, Math.max(0, times[i]));
    bctx.drawImage(v, 0, 0, big.width, big.height);
    frames.push({ t: Number(times[i].toFixed(2)), image: big.toDataURL("image/jpeg", 0.65) });
  }
  v.removeAttribute("src");
  v.load();
  return { frames, duration };
}
