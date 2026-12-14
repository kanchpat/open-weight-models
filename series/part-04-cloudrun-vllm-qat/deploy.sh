#!/usr/bin/env bash
# Copyright 2026 Kanchana Patlolla & Anusha Sabbineni
# Licensed under the Apache License, Version 2.0
# Unofficial practitioner guide — not an officially supported Google product.
#
# Helper script to deploy, inspect, smoke-test, or delete the Part 4
# scale-to-zero vLLM + Gemma 4 QAT service on Google Cloud Run (1x NVIDIA L4).
#
# Usage:
#   export GOOGLE_CLOUD_PROJECT="your-project-id"
#   # Optional: export HF_TOKEN="hf_..." (Gemma 4 is Apache 2.0 & ungated; token only avoids Hub rate limits)
#   ./deploy.sh deploy         # Deploy IAM-authenticated service (min-instances=0)
#   ./deploy.sh test           # Send an authenticated OpenAI-compatible smoke test
#   ./deploy.sh status         # Show service URL and scaling status
#   ./deploy.sh delete         # Clean up the Cloud Run service ($0 ongoing cost)
#
# Optional overrides:
#   GOOGLE_CLOUD_LOCATION  (default: us-central1; must support Cloud Run L4 GPUs)
#   SERVICE_NAME           (default: vllm-gemma4-e4b-qat)
#   MODEL_ID               (default: google/gemma-4-E4B-it-qat-w4a16-ct)
#                          (smallest option: google/gemma-4-E2B-it-qat-w4a16-ct)
#   HF_TOKEN_SECRET        (optional Secret Manager secret name, e.g. hf-token:latest)
#   QUANTIZATION           (default: compressed-tensors; set "none" for bf16 base)
#   MAX_MODEL_LEN          (default: 8192)
#   ENABLE_PREFIX_CACHING  (default: true)
#   ENFORCE_EAGER          (default: true; faster cold starts on scale-to-zero)
#   GPU_ZONAL_REDUNDANCY   (default: false; matches Cloud Run's automatic L4 grant; set "true" if your quota is zonal-redundant)
#   IMAGE                  (default: Vertex AI Model Garden pytorch-vllm-serve:gemma4)

set -euo pipefail

ACTION="${1:-deploy}"
PROJECT="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-vllm-gemma4-e4b-qat}"
MODEL_ID="${MODEL_ID:-google/gemma-4-E4B-it-qat-w4a16-ct}"
QUANTIZATION="${QUANTIZATION:-compressed-tensors}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-8192}"
ENABLE_PREFIX_CACHING="${ENABLE_PREFIX_CACHING:-true}"
ENFORCE_EAGER="${ENFORCE_EAGER:-true}"
GPU_ZONAL_REDUNDANCY="${GPU_ZONAL_REDUNDANCY:-false}"
IMAGE="${IMAGE:-us-docker.pkg.dev/vertex-ai/vertex-vision-model-garden-dockers/pytorch-vllm-serve:gemma4}"

if [[ -z "$PROJECT" || "$PROJECT" == "(unset)" ]]; then
  echo "Error: Set GOOGLE_CLOUD_PROJECT or run 'gcloud config set project <PROJECT_ID>'." >&2
  exit 1
fi

case "$ACTION" in
  deploy)
    echo "Deploying ${SERVICE_NAME} (${MODEL_ID}) to Cloud Run GPU (1x L4, scale-to-zero)..."
    echo "  Project: ${PROJECT} | Region: ${REGION}"

    # Build comma-separated vLLM arguments for the pre-built Model Garden container.
    # Note: pytorch-vllm-serve:gemma4 requires --command=vllm when invoked directly.
    VLLM_ARGS=(
      "serve"
      "${MODEL_ID}"
      "--host=0.0.0.0"
      "--port=8080"
      "--dtype=bfloat16"
      "--max-model-len=${MAX_MODEL_LEN}"
      "--max-num-seqs=32"
      "--gpu-memory-utilization=0.90"
      "--tensor-parallel-size=1"
      "--enable-chunked-prefill"
      "--generation-config=auto"
      "--enable-auto-tool-choice"
      "--tool-call-parser=gemma4"
      "--reasoning-parser=gemma4"
    )
    if [[ -n "$QUANTIZATION" && "$QUANTIZATION" != "none" ]]; then
      VLLM_ARGS+=("--quantization=${QUANTIZATION}")
    fi
    if [[ "$ENABLE_PREFIX_CACHING" == "true" ]]; then
      VLLM_ARGS+=("--enable-prefix-caching")
    fi
    if [[ "$ENFORCE_EAGER" == "true" ]]; then
      VLLM_ARGS+=("--enforce-eager")
    fi

    ARGS_CSV="$(IFS=,; echo "${VLLM_ARGS[*]}")"

    ENV_FLAGS=("--set-env-vars=HF_HOME=/tmp/huggingface,VLLM_NO_USAGE_STATS=1")
    if [[ -n "${HF_TOKEN_SECRET:-}" ]]; then
      ENV_FLAGS+=("--set-secrets=HF_TOKEN=${HF_TOKEN_SECRET}")
    elif [[ -n "${HF_TOKEN:-}" ]]; then
      echo "  Using HF_TOKEN from environment (for production, prefer HF_TOKEN_SECRET via Secret Manager)."
      ENV_FLAGS=("--set-env-vars=HF_HOME=/tmp/huggingface,VLLM_NO_USAGE_STATS=1,HF_TOKEN=${HF_TOKEN}")
    else
      echo "  No HF_TOKEN set (optional — Gemma 4 is Apache 2.0 & ungated; set HF_TOKEN only if you hit Hub rate limits)."
    fi

    gcloud services enable run.googleapis.com --project="${PROJECT}" --quiet

    REDUNDANCY_FLAG="--gpu-zonal-redundancy"
    if [[ "$GPU_ZONAL_REDUNDANCY" == "false" ]]; then
      REDUNDANCY_FLAG="--no-gpu-zonal-redundancy"
    fi

    gcloud run deploy "${SERVICE_NAME}" \
      --project="${PROJECT}" \
      --region="${REGION}" \
      --image="${IMAGE}" \
      --command="vllm" \
      --args="${ARGS_CSV}" \
      --execution-environment=gen2 \
      --cpu=8 \
      --memory=32Gi \
      --gpu=1 \
      --gpu-type=nvidia-l4 \
      "${REDUNDANCY_FLAG}" \
      --no-cpu-throttling \
      --min-instances=0 \
      --max-instances=1 \
      --concurrency=16 \
      --timeout=600 \
      --port=8080 \
      --startup-probe="tcpSocket.port=8080,initialDelaySeconds=60,periodSeconds=30,timeoutSeconds=15,failureThreshold=16" \
      --no-allow-unauthenticated \
      --labels="series=open-weight-models,part=part-04" \
      "${ENV_FLAGS[@]}"

    SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
      --project="${PROJECT}" --region="${REGION}" --format='value(status.url)')"
    echo ""
    echo "Deployed (IAM-protected, min-instances=0): ${SERVICE_URL}"
    echo "Run './deploy.sh test' to smoke-test, or './deploy.sh delete' when done."
    ;;

  status)
    gcloud run services describe "${SERVICE_NAME}" \
      --project="${PROJECT}" \
      --region="${REGION}" \
      --format="table(metadata.name,status.url,spec.template.metadata.annotations['autoscaling.knative.dev/minScale'],status.conditions[0].status)"
    ;;

  test)
    SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
      --project="${PROJECT}" --region="${REGION}" --format='value(status.url)')"
    ID_TOKEN="$(gcloud auth print-identity-token)"
    echo "Testing ${SERVICE_URL}/v1/chat/completions (first request after idle may trigger a cold start)..."
    curl -sS -X POST "${SERVICE_URL}/v1/chat/completions" \
      -H "Authorization: Bearer ${ID_TOKEN}" \
      -H "Content-Type: application/json" \
      -d "{
        \"model\": \"${MODEL_ID}\",
        \"messages\": [{\"role\": \"user\", \"content\": \"In one sentence, what is vLLM automatic prefix caching?\"}],
        \"max_tokens\": 128,
        \"temperature\": 0.1,
        \"chat_template_kwargs\": {\"enable_thinking\": false}
      }" | python3 -m json.tool
    ;;

  delete)
    echo "Deleting Cloud Run service ${SERVICE_NAME} in ${REGION} (${PROJECT})..."
    gcloud run services delete "${SERVICE_NAME}" \
      --project="${PROJECT}" \
      --region="${REGION}" \
      --quiet
    echo "Deleted."
    ;;

  *)
    echo "Usage: $0 {deploy|status|test|delete}" >&2
    exit 1
    ;;
esac
