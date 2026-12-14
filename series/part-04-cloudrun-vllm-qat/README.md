# Part 4 (Dec 11, 2026): When & How to Self-Host — Scale-to-Zero vLLM & QAT Open Models on Cloud Run

> **Authored & Built by:** Kanchana Patlolla & Anusha Sabbineni  
> **⚠️ Unofficial Google Guide:** Independent practitioner guide — not an officially supported Google product, official Google Cloud documentation, or legal/financial advice. Views expressed are the authors' own.

**Stack & Models:** Google Cloud Run GPUs (`1× NVIDIA L4`, scale-to-zero) + `vLLM` + `Gemma 4` QAT (`google/gemma-4-E4B-it-qat-w4a16-ct`, 1-line swap to `E2B` / `12B`, `Apache 2.0`)

## Overview
Answers when to graduate beyond serverless **Vertex AI OpenMaaS** (`$0.907/1M` output tokens, the Day-1 default below `73%` GPU utilization) without burning money on idle 24/7 GPU clusters: deploys an **IAM-authenticated, scale-to-zero `vLLM` container** (`--min-instances=0`) on **Cloud Run GPUs** with automatic prefix caching, native `gemma4` tool calling, single-token calibrated `logprobs` scoring (*Pattern 1 — Netflix `GenRec`*), and a companion **QAT vs. naive 4-bit PTQ** tool-calling benchmark.

## Lab 3 notebooks

| Notebook | What it shows | Runs on | Open |
| :--- | :--- | :--- | :--- |
| [cloudrun_vllm_gemma4_qat.ipynb](cloudrun_vllm_gemma4_qat.ipynb) | End-to-end scale-to-zero `vLLM` + `Gemma 4 E4B` QAT (`W4A16`) deployment on Cloud Run (`1× L4`, IAM-protected): `73%` duty-cycle gate chart, cold vs. cached-prefix streaming TTFT benchmark (plus byte-0 cache-invalidation control), 2-turn native tool calling, 1-token `logprobs` queue scoring (*Pattern 1*), drop-in Part 3 ADK `LiteLlm` swap, and teardown. | CPU Colab + GCP project with Cloud Run L4 quota | [Colab](https://colab.research.google.com/github/kanchpat/open-weight-models/blob/main/series/part-04-cloudrun-vllm-qat/cloudrun_vllm_gemma4_qat.ipynb) |
| [gemma4_qat_vs_ptq_toolcalling.ipynb](gemma4_qat_vs_ptq_toolcalling.ipynb) | **Bonus:** Sequential head-to-head benchmark comparing **naive 4-bit PTQ** (`bitsandbytes` `fp4`/`nf4`) vs. **official `Gemma 4` QAT** (`W4A16` `compressed-tensors`) across 9 deterministic checks (8 scenarios: strict JSON, single-turn tool calls, 2-turn `M1a`/`M1b` carryover, and tool restraint) — defaults to `E2B` on T4 (`E4B` on L4) with peak VRAM, latency, and raw failure diffs. | Free Colab T4 (16 GB) or L4 (24 GB) GPU *(no GCP project needed)* | [Colab](https://colab.research.google.com/github/kanchpat/open-weight-models/blob/main/series/part-04-cloudrun-vllm-qat/gemma4_qat_vs_ptq_toolcalling.ipynb) |

> **Zero-gate Hugging Face downloads:** Unlike earlier Gemma releases, **`Gemma 4` is Apache 2.0 and ungated** on Hugging Face — no license click-through is required. Adding a free **`HF_TOKEN`** (in Colab **Secrets** or your shell) is still recommended to speed up downloads and avoid anonymous Hub rate limits on shared IPs.

## Quick CLI deploy (optional)

This folder also includes a minimal [Dockerfile](Dockerfile) (for custom container builds) and [deploy.sh](deploy.sh) (for deploying Vertex AI Model Garden's pre-built `pytorch-vllm-serve:gemma4` image directly from your terminal):

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
# Optional: export HF_TOKEN="hf_..." (not required for ungated Gemma 4; avoids shared-IP Hub rate limits)

./deploy.sh deploy   # Deploys IAM-protected 1x L4 service (min-instances=0)
./deploy.sh test     # Runs an authenticated OpenAI-compatible smoke test
./deploy.sh status   # Prints service URL and minScale status
./deploy.sh delete   # Deletes the Cloud Run service when finished
```

To use the absolute smallest Gemma 4 checkpoint for faster cold starts, override `MODEL_ID`:

```bash
MODEL_ID="google/gemma-4-E2B-it-qat-w4a16-ct" ./deploy.sh deploy
```

## Graduating to Production

- **Model sizing on Cloud Run GPUs:**
  - `google/gemma-4-E2B-it-qat-w4a16-ct` (`~8.3 GB` QAT vs. `10.2 GB` BF16) and `google/gemma-4-E4B-it-qat-w4a16-ct` (`11.5 GB` QAT vs. `16.0 GB` BF16): Fit comfortably on **`1× NVIDIA L4` (24 GB VRAM)** with `~10–12+ GB` of KV-cache headroom for prefix caching.
  - `google/gemma-4-12B-it-qat-w4a16-ct`: Higher capacity on **`1× NVIDIA L4` (24 GB VRAM)** with `W4A16` quantization.
  - `Gemma 4 26B-A4B` (MoE — all 26B weights still reside in VRAM) / `31B` dense: Target higher-VRAM GPUs such as **NVIDIA RTX PRO 6000** on Cloud Run GPUs (or keep on **Vertex AI OpenMaaS** below `73%` duty cycle).
- **Faster cold starts (`0 → 1`):** Pulling weights from Hugging Face works great for labs. In production, store checkpoints in **Google Cloud Storage** and stream them concurrently with `vLLM`'s `--load-format=runai_streamer` (or bake weights into an Artifact Registry image using BuildKit secrets — see commented block in [Dockerfile](Dockerfile)). Keep `--enforce-eager` on bursty scale-to-zero services to skip CUDA graph capture; disable it on steady high-QPS services for higher decode throughput.
- **Secrets & auth:** Always keep `--no-allow-unauthenticated` and pass `HF_TOKEN` via **Secret Manager** (`--set-secrets`) instead of plain environment variables. Refresh IAM identity tokens before their 1-hour expiry when calling from Part 3's ADK `LiteLlm` worker.
- **Dedicated vs. scale-to-zero:** Once sustained GPU utilization climbs past **`73%`**, graduate from scale-to-zero to reserved 24/7 capacity (or stay on Vertex AI OpenMaaS if you no longer need custom `vLLM` flags).
- **Dedicated prefill-only scoring (*Pattern 1*):** Step 5 approximates single-pass scoring with `max_tokens=1, logprobs=True` on the same container; for true `output_tokens: 0` production ranking/guardrails, deploy a pooling/decision container (`vLLM` `--runner pooling` or [`GoogleCloudPlatform/dgem`](https://github.com/GoogleCloudPlatform/dgem)).

## Video walkthrough

*Video walkthrough link unlocks with the Part 4 release.*
