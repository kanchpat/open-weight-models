# Copyright 2026 Kanchana Patlolla & Anusha Sabbineni
# Licensed under the Apache License, Version 2.0
# Unofficial practitioner guide — not an officially supported Google product.
#
# Open-Weight AI Models Series · Part 4: Scale-to-Zero vLLM + Gemma 4 QAT on Cloud Run GPUs
#
# Pre-built option:
#   You can deploy the base Vertex AI Model Garden vLLM image directly without building
#   this Dockerfile (see deploy.sh and cloudrun_vllm_gemma4_qat.ipynb).
#
# Custom build option (use when you want custom entrypoint defaults or baked weights):
#   docker build -t REGION-docker.pkg.dev/PROJECT_ID/REPO/vllm-gemma4-qat:latest .

FROM us-docker.pkg.dev/vertex-ai/vertex-vision-model-garden-dockers/pytorch-vllm-serve:gemma4

# Default to Gemma 4 E4B QAT (W4A16 compressed-tensors, Apache 2.0, 11.5 GB QAT vs. 16.0 GB BF16).
# For the smallest footprint / fastest cold start, switch to:
#   google/gemma-4-E2B-it-qat-w4a16-ct
# For larger capacity on 1x L4 (24 GB VRAM), try:
#   google/gemma-4-12B-it-qat-w4a16-ct
ENV MODEL_ID="google/gemma-4-E4B-it-qat-w4a16-ct" \
    QUANTIZATION="compressed-tensors" \
    DTYPE="bfloat16" \
    PORT="8080" \
    MAX_MODEL_LEN="8192" \
    MAX_NUM_SEQS="32" \
    GPU_MEMORY_UTILIZATION="0.90" \
    ENABLE_PREFIX_CACHING="true" \
    ENFORCE_EAGER="true" \
    HF_HOME="/tmp/huggingface" \
    HF_HUB_ENABLE_HF_TRANSFER="1" \
    VLLM_NO_USAGE_STATS="1"

# ---------------------------------------------------------------------------
# Optional: Bake weights into the image for faster Cloud Run cold starts.
# Pass your Hugging Face token via BuildKit secret so it NEVER persists in layers:
#   DOCKER_BUILDKIT=1 docker build --secret id=hf_token,env=HF_TOKEN ...
# For production, prefer streaming weights from GCS (--load-format=runai_streamer)
# or mounting a GCS bucket via Cloud Storage FUSE instead of huge images.
# ---------------------------------------------------------------------------
# ARG BAKE_MODEL="false"
# RUN --mount=type=secret,id=hf_token \
#     if [ "$BAKE_MODEL" = "true" ]; then \
#       HF_TOKEN="$(cat /run/secrets/hf_token)" \
#       huggingface-cli download "$MODEL_ID" --local-dir /models/model; \
#     fi

EXPOSE 8080

# Reset base image entrypoint and launch vLLM via exec so it runs as PID 1 (clean SIGTERM handling).
# --enforce-eager skips CUDA graph capture to cut cold-start latency on scale-to-zero.
# Set ENFORCE_EAGER=false for steady high-throughput traffic where peak decode TPS matters.
ENTRYPOINT []
CMD set -eu; \
    set -- \
      --host=0.0.0.0 \
      --port="${PORT}" \
      --dtype="${DTYPE}" \
      --max-model-len="${MAX_MODEL_LEN}" \
      --max-num-seqs="${MAX_NUM_SEQS}" \
      --gpu-memory-utilization="${GPU_MEMORY_UTILIZATION}" \
      --tensor-parallel-size=1 \
      --enable-chunked-prefill \
      --generation-config=auto \
      --enable-auto-tool-choice \
      --tool-call-parser=gemma4 \
      --reasoning-parser=gemma4; \
    if [ "${QUANTIZATION}" != "none" ] && [ -n "${QUANTIZATION}" ]; then \
      set -- "$@" --quantization="${QUANTIZATION}"; \
    fi; \
    if [ "${ENABLE_PREFIX_CACHING}" = "true" ]; then \
      set -- "$@" --enable-prefix-caching; \
    fi; \
    if [ "${ENFORCE_EAGER}" = "true" ]; then \
      set -- "$@" --enforce-eager; \
    fi; \
    exec vllm serve "${MODEL_ID}" "$@"
