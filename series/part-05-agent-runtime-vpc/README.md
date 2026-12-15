# Part 5 (Dec 11, 2026): Sovereign & Matter-Isolated Agents — In-VPC Open Weights + System 1 Guardrails on Agent Runtime

> **Authored & Built by:** Kanchana Patlolla & Anusha Sabbineni  
> **⚠️ Unofficial Google Guide:** Independent practitioner guide — not an officially supported Google product, official Google Cloud documentation, or legal/financial advice. Views expressed are the authors' own.

**Stack & Models:** Vertex AI Agent Runtime (Agent Engine) + `Gemma 4` (`Vertex AI OpenMaaS` or Part 4 `Cloud Run vLLM`) + Google Cloud Model Armor + Cloud DLP (Sensitive Data Protection) + `System 1` Guardrails (`gemini-decision-1` → 1-line swap to Apache 2.0 [`dgem`](https://github.com/GoogleCloudPlatform/dgem)) + In-VPC PSC / VPC-SC Blueprint

## Overview
Moves open-weight agents into regulated production (**Quadrant II — Govern & Audit**): proves why raw model weights cannot be trusted alone for safety (`$1,200` weight abliteration & `92%` assistant-prefill bypass, *Watch-Out #4*) and builds a **4-layer defense-in-depth, matter-isolated Google ADK agent** (*Pattern 3 — Harvey*, *Pattern 5 — Uber GenAI Gateway*):
1. **Immutable `SHA-256` Supply-Chain Pinning (*Driver #2* & *Watch-Out #6*):** Fail-closed startup verification of upstream `Gemma 4` `model.safetensors` & `tokenizer.json` LFS `SHA-256` digests, immutable `@sha256:...` container images, permissive license allowlist (`Apache-2.0` / `MIT` / `OpenMDW`), and US/EU sovereign origin policy.
2. **Bidirectional PII Redaction Vault (*Pattern 5 — Uber*):** Real **Google Cloud DLP (`dlp.googleapis.com`)** inspection into matter-partitioned placeholders (`[SSN_1]`, `[EMAIL_1]`, `[PHONE_1]`, `[WIRE_ACCT_1]`) so raw PII never reaches the LLM or logs, with least-privilege selective egress re-hydration.
3. **Layered Runtime Guardrails (*Watch-Out #4*):** Deterministic **Assistant-Prefill Blocker** + regional **Google Cloud Model Armor (`modelarmor.googleapis.com`)** + single-pass **`System 1` Guardrail (`output_tokens: 0`)** with normalized **Shannon hesitation** ($H/\ln 2$) gating (`ALLOW` / `ESCALATE_HUMAN` / `BLOCK`).
4. **Managed Sovereign Runtime & In-VPC Blueprint:** Packages the reusable [`sovereign_agent/`](sovereign_agent/) module onto **Vertex AI Agent Runtime (Agent Engine)** with isolated remote sessions, optional **Private Service Connect Interface (`psc_interface_config`)**, and a copy-paste **VPC Service Controls (VPC-SC)** blueprint ([`infra/setup_vpc_sc_psc.sh`](infra/setup_vpc_sc_psc.sh)).

## Lab 4 notebooks

| Notebook | What it shows | Runs on | Open |
| :--- | :--- | :--- | :--- |
| [sovereign_agent_guardrails.ipynb](sovereign_agent_guardrails.ipynb) | End-to-end 4-layer sovereign guardrails workbench & 6-scenario red-team benchmark: live upstream `SHA-256` supply-chain pin + tamper tests, Cloud DLP bidirectional PII vault with cross-matter isolation, live assistant-prefill attack → prefill blocker, regional **Model Armor** + **`System 1` hesitation gate**, hardened ADK M&A advisor (`MATTER-HELIOS` vs `MATTER-TITAN`), and Plotly defense-layer latency chart. | CPU Colab + GCP project (`aiplatform`, `modelarmor`, `dlp`) *(no GPU quota needed)* | [Colab](https://colab.research.google.com/github/kanchpat/open-weight-models/blob/main/series/part-05-agent-runtime-vpc/sovereign_agent_guardrails.ipynb) |
| [deploy_agent_runtime_vpc.ipynb](deploy_agent_runtime_vpc.ipynb) | **Bonus:** Packages and deploys the reusable [`sovereign_agent/`](sovereign_agent/) `AdkApp` onto **Vertex AI Agent Runtime (Agent Engine)** with automatic service-agent IAM grants, zero-secret serialization (`env_vars`), optional **Private Service Connect Interface (`psc_interface_config`)**, live remote multi-matter isolation tests, and teardown. | CPU Colab + GCP project (`aiplatform`, `modelarmor`, `dlp`, `storage`) *(no GPU quota needed)* | [Colab](https://colab.research.google.com/github/kanchpat/open-weight-models/blob/main/series/part-05-agent-runtime-vpc/deploy_agent_runtime_vpc.ipynb) |

## Reusable package & production VPC-SC blueprint

- **[`sovereign_agent/`](sovereign_agent/):** Pickle-safe Python package (`guardrails.py`, `agent.py`, `checkpoint_manifest.json`) shared by both notebooks and uploaded via `extra_packages=["sovereign_agent"]` to Vertex AI Agent Engine.
- **[`infra/setup_vpc_sc_psc.sh`](infra/setup_vpc_sc_psc.sh):** Production `gcloud` blueprint (defaults to `--dry-run`) for provisioning an isolated VPC, Compute Network Attachment (Agent Engine PSC Interface), Private Service Connect endpoint for Google APIs & regional Model Armor (`modelarmor.<region>.rep.googleapis.com`), and a **VPC Service Controls** perimeter:

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GCP_PROJECT_NUMBER="123456789012"
export ACCESS_POLICY_ID="your-org-access-policy-id"

# Inspect exact commands safely first (default: --dry-run)
./infra/setup_vpc_sc_psc.sh

# Apply once approved by your Org / Network Admin
./infra/setup_vpc_sc_psc.sh --apply
```

## Graduating to Production

- **System 1 Guardrail → In-VPC Apache 2.0 `dgem`:** Both notebooks default to `GATE_BACKEND = "gemini_decision"` for zero-GPU Colab simplicity. For strict zero-egress VPC deployments, deploy [`GoogleCloudPlatform/dgem`](https://github.com/GoogleCloudPlatform/dgem) (`DiffusionGemma`) inside your private VPC and flip `GATE_BACKEND = "dgem"` + `DGEM_GATEWAY_URL` — the exact same `/v1/systemone` schema and Shannon hesitation gating apply without changing a line of ADK agent code.
- **Open-Weight Model Backend → Self-Hosted In-VPC `vLLM` or Tier 4 Auditable Weights:** Flip `OPEN_BACKEND = "cloudrun_vllm"` in Step 0 to route the hardened agent directly to your Part 4 Cloud Run `vLLM` service (with `--ingress=internal`), or swap the `checkpoint_manifest.json` anchor to **Tier 4 auditable checkpoints** (`Ai2 Olmo 3`, `Aleph Alpha Kolibri`) when regulators require full pre-training corpus provenance.
- **Secrets & IAM Hygiene:** Never bake API keys into `agent_engine.pkl` or container layers. Pass runtime tokens through **Secret Manager** and grant the Vertex AI Reasoning Engine service agent (`service-<PROJECT_NUMBER>@gcp-sa-aiplatform-re.iam.gserviceaccount.com`) only least-privilege roles (`roles/aiplatform.user`, `roles/modelarmor.user`, `roles/dlp.user`).
- **Model Armor inside VPC-SC:** Model Armor templates and data processing are strictly regional (`modelarmor.<region>.rep.googleapis.com`). Always route through a Private Service Connect endpoint (`--target-google-apis-bundle=vpc-sc`) and include `modelarmor.googleapis.com` in your VPC-SC restricted services list.

## Video walkthrough

*Video walkthrough link unlocks with the Part 5 release.*
