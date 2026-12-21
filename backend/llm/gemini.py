"""One door to Gemini. Every model call in the project goes through here.

What it handles:
- model chains: try the first model, step down on quota (429) or overload (503) errors
- a SQLite cache keyed by (model, prompt), so reruns and repeated questions cost nothing
- pacing: free-tier limits are per minute, so we space calls out per model
- a call log (model, latency, tokens, cache hit) that the Evaluation page shows
"""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

PRO = os.getenv("GEMINI_MODEL_PRO", "gemini-3.8-flash")
FAST = os.getenv("GEMINI_MODEL_FAST", "gemini-3.1-flash-lite")
LITE = os.getenv("GEMINI_MODEL_LITE", "gemini-3.5-flash-lite")
EMBED = os.getenv("GEMINI_MODEL_EMBED", "gemini-embedding-001")
EMBED_DIM = 768

CHAINS = {
    # offline reasoning and vision: strongest free models first (5 RPM / 20 RPD each)
    "strong": [PRO, "gemini-3.6-flash", "gemini-3.5-flash", FAST],
    # perception, live chat, rule compiler: Flash-Lite (15 RPM / 500 RPD each)
    "fast": [FAST, LITE, "gemini-3.5-flash"],
    # uploaded clips: someone is waiting, so only models that answered quickly when tested
    "vision": [LITE, FAST, "gemini-3.5-flash"],
}
# A hung request must not use up the whole serverless budget: give up and try the next model.
TIMEOUT_S = {"fast": 20, "vision": 28, "strong": 90}
# Total time across all tries, under the 120 s limit of the serverless function.
DEADLINE_S = {"fast": 60, "vision": 100}
RPM = {PRO: 5, "gemini-3.6-flash": 5, "gemini-3.5-flash": 5, FAST: 15, LITE: 15, EMBED: 100}

BAKED_CACHE = ROOT / "data" / "cache" / "llm_cache.sqlite"
# On Vercel the code folder is read-only; only /tmp can be written.
ON_VERCEL = bool(os.getenv("VERCEL"))
CACHE_PATH = Path(os.getenv("LLM_CACHE_PATH", "/tmp/llm_cache.sqlite" if ON_VERCEL else BAKED_CACHE))
LOG_PATH = Path(os.getenv("LLM_LOG_PATH", "/tmp/llm_calls.jsonl" if ON_VERCEL
                          else ROOT / "data" / "processed" / "llm_calls.jsonl"))


class LLMUnavailable(Exception):
    """Every model in the chain failed. Callers fall back to a non-LLM path."""


class Gemini:
    def __init__(self):
        key = os.getenv("GEMINI_API_KEY", "").strip()
        self.client = genai.Client(api_key=key) if key else None
        self.last_call: dict[str, float] = {}
        self.lock = threading.Lock()
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        if CACHE_PATH != BAKED_CACHE and not CACHE_PATH.exists() and BAKED_CACHE.exists():
            shutil.copy(BAKED_CACHE, CACHE_PATH)  # start from the committed cache
        self.db = sqlite3.connect(CACHE_PATH, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, model TEXT, response TEXT, created REAL)")
        self.offline_only = os.getenv("LLM_OFFLINE_ONLY") == "1"  # tests: cache or fail, never call out

    # ---- cache -------------------------------------------------------------------------------
    @staticmethod
    def _key(model: str, payload: str) -> str:
        return hashlib.sha256(f"{model}\n{payload}".encode()).hexdigest()

    def _cache_get(self, model, payload):
        row = self.db.execute("SELECT response FROM cache WHERE key=?", (self._key(model, payload),)).fetchone()
        return row[0] if row else None

    def _cache_put(self, model, payload, response):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?)",
                            (self._key(model, payload), model, response, time.time()))
            self.db.commit()

    # ---- pacing + logging ----------------------------------------------------------------------
    def _pace(self, model):
        gap = 60.0 / RPM.get(model, 10) + 0.5
        wait = self.last_call.get(model, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        self.last_call[model] = time.time()

    def _log(self, **row):
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        row["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        with self.lock, open(LOG_PATH, "a") as f:
            f.write(json.dumps(row) + "\n")

    # ---- calls ---------------------------------------------------------------------------------
    def _call(self, job, chain, contents, config, payload_for_cache, pace=True):
        """Try each model in the chain. Returns (response_text, model, meta)."""
        models = CHAINS[chain] if isinstance(chain, str) else chain
        # Repeat-run experiments (variance) need fresh answers: skip the cache for these jobs, and don't store.
        skip = job in os.getenv("LLM_SKIP_CACHE", "").split(",")
        for model in [] if skip else models:
            hit = self._cache_get(model, payload_for_cache)
            if hit is not None:
                self._log(job=job, model=model, cached=True, ok=True, latency_ms=0)
                return hit, model, {"cached": True}
        if self.offline_only or self.client is None:
            raise LLMUnavailable("offline mode and no cached answer")

        limit = TIMEOUT_S.get(chain, 45) if isinstance(chain, str) else 45
        config = config.model_copy(update={"http_options": types.HttpOptions(timeout=limit * 1000)})
        last_err, dead = None, set()
        stop_at = time.time() + DEADLINE_S.get(chain, 600) if isinstance(chain, str) else float("inf")
        # Two passes: an overloaded model (503) is skipped at once, not waited on, and retried at the end.
        for attempt in range(2):
            for model in models:
                if model in dead or time.time() + 10 > stop_at:
                    continue
                if pace:
                    self._pace(model)
                t0 = time.time()
                try:
                    resp = self.client.models.generate_content(model=model, contents=contents, config=config)
                    text = resp.text or ""
                    usage = resp.usage_metadata
                    meta = {"cached": False, "latency_ms": int((time.time() - t0) * 1000),
                            "in_tokens": getattr(usage, "prompt_token_count", None),
                            "out_tokens": getattr(usage, "candidates_token_count", None)}
                    self._log(job=job, model=model, ok=True, **meta)
                    if not skip:
                        self._cache_put(model, payload_for_cache, text)
                    return text, model, meta
                except errors.APIError as e:
                    last_err = e
                    self._log(job=job, model=model, ok=False, cached=False, error=f"{e.code}",
                              latency_ms=int((time.time() - t0) * 1000))
                    if e.code not in (429, 500, 503) or (e.code == 429 and "per day" in str(e).lower()):
                        dead.add(model)  # retrying this one cannot help
                except Exception as e:  # timeout, network trouble, bad response
                    last_err = e
                    dead.add(model)
                    self._log(job=job, model=model, ok=False, cached=False, error=type(e).__name__)
            if attempt == 0 and len(dead) < len(models):
                time.sleep(2)
        raise LLMUnavailable(str(last_err)[:200])

    def complete_json(self, job: str, prompt: str, schema, chain="fast", system: str | None = None,
                      images: list[bytes] | None = None, temperature: float = 0.0):
        """Structured output: returns (parsed pydantic object, model, meta)."""
        parts = [types.Part.from_bytes(data=img, mime_type="image/jpeg") for img in images or []]
        parts.append(types.Part.from_text(text=prompt))
        config = types.GenerateContentConfig(
            temperature=temperature, system_instruction=system, response_mime_type="application/json",
            response_json_schema=schema.model_json_schema())
        img_hash = hashlib.sha256(b"".join(images or [])).hexdigest()
        payload = json.dumps({"s": system, "p": prompt, "schema": schema.__name__, "img": img_hash})
        text, model, meta = self._call(job, chain, [types.Content(role="user", parts=parts)], config, payload)
        return schema.model_validate_json(text), model, meta

    def complete_frames(self, job: str, prompt: str, schema, images: list[bytes], labels: list[str], chain="vision"):
        """Like complete_json, but each image is preceded by its own label so the model can cite it."""
        parts = []
        for label, img in zip(labels, images):
            parts += [types.Part.from_text(text=label), types.Part.from_bytes(data=img, mime_type="image/jpeg")]
        parts.append(types.Part.from_text(text=prompt))
        config = types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json",
                                             response_json_schema=schema.model_json_schema())
        payload = json.dumps({"p": prompt, "l": labels, "schema": schema.__name__,
                              "img": hashlib.sha256(b"".join(images)).hexdigest()})
        text, model, meta = self._call(job, chain, [types.Content(role="user", parts=parts)], config, payload)
        return schema.model_validate_json(text), model, meta

    def complete_text(self, job: str, prompt: str, chain="fast", system: str | None = None, temperature=0.0):
        config = types.GenerateContentConfig(temperature=temperature, system_instruction=system)
        payload = json.dumps({"s": system, "p": prompt, "t": "text"})
        return self._call(job, chain, prompt, config, payload)

    def embed(self, texts: list[str], task: str = "RETRIEVAL_DOCUMENT") -> np.ndarray:
        """Unit-length embeddings, one row per text. Cached per text, sent 100 at a time."""
        out: dict[str, list[float]] = {}
        missing = []
        for t in dict.fromkeys(texts):
            hit = self._cache_get(EMBED, f"{task}|{EMBED_DIM}|{t}")
            if hit is not None:
                out[t] = json.loads(hit)
            else:
                missing.append(t)
        if missing:
            if self.client is None or self.offline_only:
                raise LLMUnavailable("no client for embeddings")
            config = types.EmbedContentConfig(task_type=task, output_dimensionality=EMBED_DIM)
            for i in range(0, len(missing), 100):
                chunk = missing[i:i + 100]
                if i:
                    time.sleep(61)  # the free tier counts every text as one request: 100 a minute
                t0 = time.time()
                try:
                    try:
                        resp = self.client.models.embed_content(model=EMBED, contents=chunk, config=config)
                    except errors.APIError as e:
                        if e.code != 429 or len(chunk) == 1:
                            raise
                        time.sleep(61)  # an earlier batch is still inside the one-minute window
                        resp = self.client.models.embed_content(model=EMBED, contents=chunk, config=config)
                except errors.APIError as e:
                    self._log(job="embed", model=EMBED, ok=False, cached=False, error=f"{e.code}")
                    raise LLMUnavailable(str(e)[:200])
                self._log(job="embed", model=EMBED, ok=True, cached=False, n=len(chunk),
                          latency_ms=int((time.time() - t0) * 1000))
                for t, e in zip(chunk, resp.embeddings):
                    out[t] = e.values
                    self._cache_put(EMBED, f"{task}|{EMBED_DIM}|{t}", json.dumps(e.values))
        mat = np.array([out[t] for t in texts], dtype=np.float32)
        # Gemini only returns unit vectors at full size; shortened ones must be normalised here.
        return mat / np.linalg.norm(mat, axis=1, keepdims=True)

    def chat_step(self, job: str, contents: list, tools: list, system: str, chain="fast"):
        """One turn of a tool-calling conversation. Not cached (each turn depends on live tool results)."""
        models = CHAINS[chain] if isinstance(chain, str) else chain
        if self.client is None or self.offline_only:
            raise LLMUnavailable("no client")
        config = types.GenerateContentConfig(
            temperature=0, system_instruction=system, tools=tools,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        last_err = None
        for model in models:
            t0 = time.time()
            try:
                self._pace(model)
                config = config.model_copy(update={"http_options": types.HttpOptions(timeout=30_000)})
                resp = self.client.models.generate_content(model=model, contents=contents, config=config)
                usage = resp.usage_metadata
                meta = {"model": model, "latency_ms": int((time.time() - t0) * 1000),
                        "in_tokens": getattr(usage, "prompt_token_count", None),
                        "out_tokens": getattr(usage, "candidates_token_count", None)}
                self._log(job=job, ok=True, cached=False, **meta)
                return resp, meta
            except errors.APIError as e:
                last_err = e
                self._log(job=job, model=model, ok=False, cached=False, error=f"{e.code}")
            except Exception as e:
                last_err = e
                self._log(job=job, model=model, ok=False, cached=False, error=type(e).__name__)
        raise LLMUnavailable(str(last_err)[:200])


_instance: Gemini | None = None


def get_llm() -> Gemini:
    global _instance
    if _instance is None:
        _instance = Gemini()
    return _instance
