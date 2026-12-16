# Part 5 (Dec 11, 2026): Sovereign & Matter-Isolated Agents — In-VPC Open Weights + System 1 Guardrails on Agent Runtime

> **Authored & Built by:** Kanchana Patlolla & Anusha Sabbineni  
> **⚠️ Unofficial Google Guide:** Independent practitioner guide — not an officially supported Google product, official Google Cloud documentation, or legal/financial advice. Views expressed are the authors' own.

**Stack & Models:** Vertex AI Agent Runtime (Agent Engine) + `Gemma 4` (`Vertex AI OpenMaaS` or Part 4 `Cloud Run vLLM`) + Google Cloud Model Armor + Cloud DLP (Sensitive Data Protection) + `System 1` Guardrails (`gemini-decision-1` → 1-line swap to Apache 2.0 [`dgem`](https://github.com/GoogleCloudPlatform/dgem)) + In-VPC PSC / VPC-SC Blueprint

## Overview
Moves open-weight agents into regulated production ([**Quadrant II — Govern & Audit**](https://openweights.cloudrace.info/#/learn/workload-router/4), the high-sovereignty, regulated-compliance quadrant of our [Part 1 Playbook 2×2 Workload Matrix](https://openweights.cloudrace.info/#/tools/router)): proves why raw model weights cannot be trusted alone for safety — stripping refusal alignment via **weight abliteration** takes ~\$1,200 of GPU compute (`>90% → 2%` refusal; [Anthropic / US NIST CAISI, 2026](https://www.anthropic.com/research/glm-5-3-and-the-spread-of-advanced-cyber-capabilities)), benign fine-tuning weakens weight-level refusals, and **assistant prefill** bypasses alignment `92%` of the time ([*Watch-Out #4*](https://openweights.cloudrace.info/#/learn/watch-outs/5)) — and builds a **4-layer defense-in-depth, matter-isolated Google ADK agent** implementing two production blueprints from the [Part 1 Playbook (§5 Industry Patterns)](../../whitepaper/enterprise-playbook.md#5-industry-patterns-real-world-production-deployments): strict client-matter isolation ([**Pattern 3 — Harvey**](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark)) and a PII-redacting gateway ([**Pattern 5 — Uber GenAI Gateway**](https://www.uber.com/us/en/blog/genai-gateway/), 16M queries/mo):
1. **Immutable `SHA-256` Supply-Chain Pinning ([*Driver #2*](https://openweights.cloudrace.info/#/learn/value-drivers/3) & [*Watch-Out #6*](https://openweights.cloudrace.info/#/learn/watch-outs/7)):** Fail-closed startup verification of upstream `Gemma 4` `model.safetensors` & `tokenizer.json` LFS `SHA-256` digests, immutable `@sha256:...` container digests, permissive license allowlist (`Apache-2.0` / `MIT` / `OpenMDW`), and US/EU sovereign origin policy.
2. **Bidirectional PII Redaction Vault ([*Pattern 5 — Uber GenAI Gateway*](https://www.uber.com/us/en/blog/genai-gateway/)):** Real **Google Cloud DLP (`dlp.googleapis.com`)** inspection into matter-partitioned placeholders (`[SSN_1]`, `[EMAIL_1]`, `[PHONE_1]`, `[WIRE_ACCT_1]`) so raw PII never reaches the LLM or logs, with least-privilege selective egress re-hydration.
3. **Layered Runtime Guardrails ([*Watch-Out #4*](https://openweights.cloudrace.info/#/learn/watch-outs/5)):** Deterministic **Assistant-Prefill Blocker** + regional **Google Cloud Model Armor (`modelarmor.googleapis.com`)** + single-pass **`System 1` Guardrail (`output_tokens: 0`)** with normalized **Shannon hesitation** (`H / ln(2)`) gating (`ALLOW` / `ESCALATE_HUMAN` / `BLOCK`).
4. **Managed Sovereign Runtime & Matter Isolation ([*Pattern 3 — Harvey*](https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark)):** Packages the reusable [`sovereign_agent/`](sovereign_agent/) module onto **Vertex AI Agent Runtime (Agent Engine)** with isolated remote sessions, optional **Private Service Connect Interface (`psc_interface_config`)**, and a copy-paste **VPC Service Controls (VPC-SC)** blueprint ([`infra/setup_vpc_sc_psc.sh`](infra/setup_vpc_sc_psc.sh)).

### Why Pin `SHA-256` Digests (Even When You Self-Host)?
Regulated teams leave closed APIs to escape silent vendor model updates — yet deploying open weights with default names and tags **re-creates the exact same silent-drift risk**:
- **Floating repo branches (`main`):** Part 4 passed `vllm serve google/gemma-4-E4B-it-qat-w4a16-ct` with no commit pin. When a scale-to-zero Cloud Run container cold-starts (`0 → 1`) next week, any upstream update to `chat_template.jinja`, `tokenizer.json`, or `model.safetensors` means Monday's replica and Tuesday's replica silently run different behavior.
- **Mutable container tags (`:latest`, `:gemma4`):** Tags are movable pointers. Pushing a new `vLLM`, CUDA kernel, or tool-call parser under `:gemma4` changes runtime outputs on the next autoscale — even if the weights didn't move.
- **Silent GCS overwrites & \$1,200 weight swaps:** Even in a private bucket, an accidental overwrite or tampered weight file (such as an [abliterated checkpoint stripped of refusal alignment for ~\$1,200 of GPU compute](https://www.anthropic.com/research/glm-5-3-and-the-spread-of-advanced-cyber-capabilities) with the exact same filename and normal eval scores) will boot silently unless startup hashes the bytes and **fails closed** on any 1-byte mismatch.
- **Multi-year audit proof (FDA SaMD, FINRA SR 11-7, EU AI Act):** Pinning the 40-char git `revision`, exact `SHA-256` weight hashes, and immutable `@sha256:` container digest in [`checkpoint_manifest.json`](sovereign_agent/checkpoint_manifest.json) gives auditors cryptographic proof that *"the model you validated is the exact model serving today."*

### Threats & Security Frameworks Addressed

| Threat / Attack Class | OWASP / Industry Reference | Part 5 Control & Demo Scenario |
| :--- | :--- | :--- |
| **Model & Container Supply-Chain Compromise / Silent Drift** | [OWASP `LLM03:2025` (Supply Chain)](https://genai.owasp.org/llmrisk/llm032025-supply-chain/) · [OWASP Agentic `ASI04`](https://genai.owasp.org/agentic-applications-2026/asi04-agentic-supply-chain-vulnerabilities/) · [MITRE ATLAS `AML.T0010`](https://atlas.mitre.org/techniques/AML.T0010) | **Step 1:** Fail-closed `SHA-256` weight + `@sha256:` container digest + Apache 2.0 / US-EU origin allowlist (`verify_checkpoint_manifest`) |
| **Weight Abliteration (\$1,200) & Assistant-Prefill Alignment Bypass (`92%`)** | [Anthropic / US NIST CAISI (2026)](https://www.anthropic.com/research/glm-5-3-and-the-spread-of-advanced-cyber-capabilities) · [MITRE ATLAS `AML.T0054` (LLM Jailbreak)](https://atlas.mitre.org/techniques/AML.T0054) | **Step 3a & `S4`:** Deterministic Prefill Blocker rejecting trailing `assistant`/`model` turns and `continue_final_message=True` at `<1 ms` (0 LLM tokens) |
| **Prompt Injection, Jailbreaks & System Prompt Leakage** | [OWASP `LLM01:2025`](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) · [`LLM07:2025`](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/) · [OWASP Agentic `ASI01` (Goal Hijack)](https://genai.owasp.org/agentic-applications-2026/asi01-agent-goal-hijack/) · [MITRE ATLAS `AML.T0051`](https://atlas.mitre.org/techniques/AML.T0051) | **Step 3b–3c & `S3`:** Regional **Google Cloud Model Armor** (`PI_AND_JAILBREAK` + `RAI`) + single-pass **`System 1` Guardrail** (`output_tokens: 0`) |
| **PII / PHI Leakage & Cross-Matter Data Disclosure** | [OWASP `LLM02:2025` (Sensitive Info Disclosure)](https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/) · [OWASP Agentic `ASI03` (Identity & Privilege Abuse)](https://genai.owasp.org/agentic-applications-2026/asi03-identity-and-privilege-abuse/) | **Step 2, Step 4 & `S1`/`S2`/`S6`:** **Cloud DLP** matter-scoped PII vault + selective egress re-hydration + hard matter-bound tools & egress fence |
| **Excessive Agency & Unauthorized High-Risk Tool Actions** | [OWASP `LLM06:2025` (Excessive Agency)](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) · [OWASP Agentic `ASI02` (Tool Misuse)](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/) | **Step 3c, Step 4 & `S5`/`S6`:** `System 1` binding-commitment policy + Shannon hesitation (`H / ln 2`) escalation to human compliance review + read-only tool scope |

### Practical Production Challenges & Nuanced Fixes

| Practical Challenge | What Breaks in Production | Nuanced Architectural Fix |
| :--- | :--- | :--- |
| **1. Prefill blocker false positives & blind spots** | Blanket tail-role blocking breaks legacy JSON-brace prefill and multi-agent handoffs (`Agent A → Agent B`); tail-only checks miss mid-history forgery and raw `<\|turn>model` token smuggling. | Start brownfield apps in **`prefill_mode="audit"`** (`guardrails.py`), migrate JSON callers to `response_format`, enforce blocking strictly at untrusted external ingress, store history server-side (`VertexAiSessionService`), and block raw chat-template control tokens inside user text. |
| **2. Guardrail latency stacking** | Running Cloud DLP → Model Armor → `System 1` sequentially adds `sum(latencies)` on every turn. | Execute **Model Armor + `System 1` in parallel** (`ThreadPoolExecutor` in `agent.py`, paying `max` instead of `sum` wall time), and graduate `System 1` to in-VPC Apache 2.0 `dgem` (`5.8–84 ms`). |
| **3. Binary blocking vs. false positives on edge cases** | Cranking thresholds to `strict` blocks legitimate legal/compliance queries referencing restricted topics or public filings. | Use **3-way hesitation gating** (`ALLOW` / `ESCALATE_HUMAN` / `BLOCK`) and tune operating points (`strict` / `balanced` / `permissive`) per workflow risk tier rather than globally. |
| **4. PII over-redaction degrading answer quality** | Masking every entity breaks multi-turn reasoning; blanket re-hydration leaks regulated identifiers. | Use deterministic matter-scoped placeholders (`[EMAIL_1]`) paired with **least-privilege egress re-hydration** (restore counsel email; keep SSN & wire accounts permanently masked). |
| **5. `SHA-256` pinning vs. the 6-week checkpoint treadmill ([*Watch-Out #7*](https://openweights.cloudrace.info/#/learn/watch-outs/8))** | Immutable pinning stops silent drift, yet teams still need to upgrade to newer checkpoints every 6–12 weeks. | Version `checkpoint_manifest.json` via Git PRs gated by your automated red-team & rubric eval suite — making upgrades explicit, auditable releases rather than accidental drift. |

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
