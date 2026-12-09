#!/bin/sh
# The baked-in LLM cache is read-only inside the image; copy it somewhere writable first.
[ -f data/cache/llm_cache.sqlite ] && cp data/cache/llm_cache.sqlite /tmp/llm_cache.sqlite
exec uvicorn backend.app.main:app --host 0.0.0.0 --port 7860
