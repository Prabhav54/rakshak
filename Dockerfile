# RAKSHAK API for a Hugging Face Docker Space (free CPU, port 7860).
# Data, index and LLM cache are baked in; the app only writes to /tmp at runtime.
FROM python:3.12-slim

RUN useradd -m -u 1000 user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 HF_HOME=/home/user/.cache/huggingface \
    LLM_CACHE_PATH=/tmp/llm_cache.sqlite LLM_LOG_PATH=/tmp/llm_calls.jsonl
WORKDIR /home/user/app

# CPU-only torch keeps the image small; sentence-transformers needs it for MiniLM.
COPY --chown=user requirements-api.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements-api.txt

USER user
# Download the embedding model at build time so cold starts don't hit the network.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

COPY --chown=user backend backend
COPY --chown=user prompts prompts
COPY --chown=user data data
COPY --chown=user start.sh .

EXPOSE 7860
CMD ["sh", "start.sh"]
