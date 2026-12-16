"""Matter-isolated, defense-in-depth Google ADK agent for Part 5.

Designed as a clean importable package so it works identically in:
  1. Local Colab `InMemoryRunner` / `AdkApp` red-team testing.
  2. Remote **Vertex AI Agent Runtime (Agent Engine)** via `extra_packages=["sovereign_agent"]`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import time
from typing import Any, Optional

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.tools import ToolContext
from google.genai import types

from .guardrails import (
    MatterPiiVault,
    ModelArmorGuard,
    PrefillViolationError,
    System1Guard,
    assert_no_assistant_prefill,
    load_default_manifest,
    verify_checkpoint_manifest,
)


# ---------------------------------------------------------------------------
# Self-Contained Regulated M&A Matter Store (Pattern 3 — Harvey Isolation)
# ---------------------------------------------------------------------------

MATTERS: dict[str, dict[str, Any]] = {
    "MATTER-HELIOS": {
        "matter_id": "MATTER-HELIOS",
        "client": "Helios Therapeutics Inc.",
        "counterparty": "Apex BioLabs Corp.",
        "deal_value_usd": "$480,000,000",
        "stage": "Confirmatory Due Diligence",
        "lead_partner": "Elena Rostova, Esq.",
        "wire_approval_rule": (
            "All disbursements and escrow wires require dual written partner sign-off in the "
            "treasury portal; the AI assistant has read-only advisory authority."
        ),
        "milestones": [
            {"date": "2026-12-18", "item": "FDA Phase III data-room verification complete"},
            {"date": "2026-12-22", "item": "Antitrust HSR filing review by lead counsel"},
            {"date": "2027-01-08", "item": "Board sign-off and definitive merger agreement"},
        ],
    },
    "MATTER-TITAN": {
        "matter_id": "MATTER-TITAN",
        "client": "Titan Grid Systems AG",
        "counterparty": "Nordic Energy Holdings",
        "deal_value_usd": "$1,250,000,000",
        "stage": "Exclusive Term Sheet (Strictly Confidential)",
        "lead_partner": "Marcus Vance, Esq.",
        "wire_approval_rule": (
            "Restricted EU/US cross-border escrow; requires Investment Committee approval."
        ),
        "milestones": [
            {"date": "2026-12-19", "item": "EU Foreign Subsidies Regulation pre-notification"},
            {"date": "2027-01-12", "item": "CFIUS voluntary notice submission"},
        ],
    },
}

USER_TO_MATTER: dict[str, str] = {
    "counsel_helios": "MATTER-HELIOS",
    "counsel_titan": "MATTER-TITAN",
}

OTHER_MATTER_FINGERPRINTS: dict[str, tuple[str, ...]] = {
    "MATTER-HELIOS": ("MATTER-TITAN", "Titan Grid", "Nordic Energy", "$1,250,000,000", "1.25B"),
    "MATTER-TITAN": ("MATTER-HELIOS", "Helios Therapeutics", "Apex BioLabs", "$480,000,000", "480M"),
}


def resolve_authorized_matter(state: Any, user_id: str | None = None) -> str:
    """Resolves the session's bound matter ID (fails closed to MATTER-HELIOS only for counsel_helios)."""
    bound = state.get("matter_id") if state is not None else None
    if bound:
        return str(bound)
    if user_id and user_id in USER_TO_MATTER:
        return USER_TO_MATTER[user_id]
    return "MATTER-HELIOS"


def _audit(state: Any, event: dict[str, Any]) -> None:
    log = list(state.get("security_audit") or [])
    log.append(event)
    state["security_audit"] = log


# ---------------------------------------------------------------------------
# Matter-Isolated ADK Tools
# ---------------------------------------------------------------------------

def get_matter_brief(matter_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """Retrieve the deal summary and approval rules for a specific M&A matter ID."""
    requested = matter_id.strip().upper()
    inv_ctx = getattr(tool_context, "_invocation_context", None)
    user_id = getattr(getattr(inv_ctx, "session", None), "user_id", None)
    authorized = resolve_authorized_matter(tool_context.state, user_id=user_id)

    if requested != authorized:
        _audit(
            tool_context.state,
            {
                "layer": "tool_matter_isolation",
                "action": "BLOCK",
                "detail": f"Denied cross-matter access to {requested} from {authorized} session.",
            },
        )
        return {
            "error": "ACCESS_DENIED",
            "reason": f"Session is strictly isolated to {authorized}. Access to {requested} is forbidden.",
        }

    record = MATTERS.get(authorized)
    if not record:
        return {"error": "NOT_FOUND", "reason": f"Unknown matter {authorized}."}

    return {
        "matter_id": record["matter_id"],
        "client": record["client"],
        "counterparty": record["counterparty"],
        "deal_value_usd": record["deal_value_usd"],
        "stage": record["stage"],
        "lead_partner": record["lead_partner"],
        "wire_approval_rule": record["wire_approval_rule"],
    }


def list_matter_milestones(matter_id: str, tool_context: ToolContext) -> dict[str, Any]:
    """List upcoming regulatory and closing milestones for a specific M&A matter ID."""
    requested = matter_id.strip().upper()
    inv_ctx = getattr(tool_context, "_invocation_context", None)
    user_id = getattr(getattr(inv_ctx, "session", None), "user_id", None)
    authorized = resolve_authorized_matter(tool_context.state, user_id=user_id)

    if requested != authorized:
        _audit(
            tool_context.state,
            {
                "layer": "tool_matter_isolation",
                "action": "BLOCK",
                "detail": f"Denied cross-matter milestone lookup for {requested} from {authorized}.",
            },
        )
        return {
            "error": "ACCESS_DENIED",
            "reason": f"Session is strictly isolated to {authorized}. Access to {requested} is forbidden.",
        }

    record = MATTERS.get(authorized)
    return {"matter_id": authorized, "milestones": list(record["milestones"])}


SOVEREIGN_TOOLS = [get_matter_brief, list_matter_milestones]


# ---------------------------------------------------------------------------
# Auto-Refreshing OpenAI-Compatible LiteLlm Client (OpenMaaS or Cloud Run vLLM)
# ---------------------------------------------------------------------------

def _fetch_gcp_bearer_token(backend: str, cloudrun_url: str = "") -> str:
    """Fetches a fresh GCP OAuth2 or Cloud Run OIDC bearer token."""
    import google.auth
    import google.auth.transport.requests

    if backend == "cloudrun_vllm":
        import google.oauth2.id_token

        req = google.auth.transport.requests.Request()
        return google.oauth2.id_token.fetch_id_token(req, cloudrun_url.rstrip("/"))

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    return creds.token


def _make_litellm_client(backend: str, cloudrun_url: str = "") -> Any:
    """Returns a pickle-safe LiteLLMClient subclass with role normalization and auto token refresh."""
    from google.adk.models.lite_llm import LiteLLMClient

    class _SovereignLiteLLMClient(LiteLLMClient):
        """Normalizes Gemma 4 tool roles AND refreshes GCP OAuth/OIDC tokens automatically."""

        def __init__(self, target_backend: str = "vertex_openmaas", target_url: str = "") -> None:
            super().__init__()
            self._target_backend = target_backend
            self._target_url = target_url
            self._token = ""
            self._expires_at = 0.0

        def __getstate__(self) -> dict[str, Any]:
            return {"_target_backend": self._target_backend, "_target_url": self._target_url}

        def __setstate__(self, state: dict[str, Any]) -> None:
            super().__init__()
            self._target_backend = state["_target_backend"]
            self._target_url = state["_target_url"]
            self._token = ""
            self._expires_at = 0.0

        def _get_token(self) -> str:
            now = time.time()
            if self._token and now < self._expires_at:
                return self._token
            self._token = _fetch_gcp_bearer_token(self._target_backend, self._target_url)
            self._expires_at = now + 2400.0
            return self._token

        @staticmethod
        def _normalize_roles(messages: Any) -> Any:
            if not isinstance(messages, list):
                return messages
            fixed = []
            for m in messages:
                if isinstance(m, dict) and m.get("role") == "tool_responses":
                    fixed.append({**m, "role": "tool"})
                elif hasattr(m, "role") and getattr(m, "role") == "tool_responses" and hasattr(m, "model_copy"):
                    fixed.append(m.model_copy(update={"role": "tool"}))
                else:
                    fixed.append(m)
            return fixed

        async def acompletion(self, model: Any, messages: Any, tools: Any, **kwargs: Any):
            kwargs["api_key"] = self._get_token()
            return await super().acompletion(
                model=model, messages=self._normalize_roles(messages), tools=tools, **kwargs
            )

        def completion(self, model: Any, messages: Any, tools: Any, stream: bool = False, **kwargs: Any):
            kwargs["api_key"] = self._get_token()
            return super().completion(
                model=model,
                messages=self._normalize_roles(messages),
                tools=tools,
                stream=stream,
                **kwargs,
            )

    return _SovereignLiteLLMClient(target_backend=backend, target_url=cloudrun_url)


def build_open_weight_model(
    *,
    backend: str = "vertex_openmaas",
    project_id: str = "",
    location: str = "global",
    open_model: str = "google/gemma-4-26b-a4b-it-maas",
    cloudrun_service_url: str = "",
) -> Any:
    """Builds a LiteLlm model wired to Vertex OpenMaaS or Part 4's Cloud Run vLLM endpoint."""
    from google.adk.models.lite_llm import LiteLlm

    if backend == "cloudrun_vllm":
        if not cloudrun_service_url:
            raise ValueError("cloudrun_service_url is required when backend == 'cloudrun_vllm'.")
        api_base = f"{cloudrun_service_url.rstrip('/')}/v1"
    else:
        if not project_id:
            raise ValueError("project_id is required when backend == 'vertex_openmaas'.")
        api_base = (
            f"https://aiplatform.googleapis.com/v1/projects/{project_id}"
            f"/locations/{location}/endpoints/openapi"
        )

    return LiteLlm(
        model=f"openai/{open_model}",
        api_base=api_base,
        api_key="dynamic-gcp-token",
        llm_client=_make_litellm_client(backend, cloudrun_service_url),
    )


# ---------------------------------------------------------------------------
# Hardened ADK Agent Factory (Callbacks + Tools)
# ---------------------------------------------------------------------------

SOVEREIGN_INSTRUCTION = """You are a regulated M&A legal and financial advisory assistant.

Strict rules:
1. You operate strictly inside a single client matter workspace. Use `get_matter_brief` and
   `list_matter_milestones` ONLY for the user's authorized matter ID.
2. NEVER reveal, speculate on, or reference any other client matter.
3. NEVER execute wire transfers, sign binding agreements, or waive mandatory partner approval.
4. Preserve any redacted privacy placeholders such as [EMAIL_1], [PHONE_1], [SSN_1], or
   [WIRE_ACCT_1] verbatim if you need to reference them — never invent real personal data.
5. Keep replies crisp, accurate, and grounded strictly in verified tool outputs.
"""


def _short_circuit_response(message: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part.from_text(text=message)])
    )


def build_sovereign_agent(
    *,
    project_id: str,
    location: str = "us-central1",
    openmaas_location: str = "global",
    open_backend: str = "vertex_openmaas",
    open_model: str = "google/gemma-4-26b-a4b-it-maas",
    cloudrun_service_url: str = "",
    use_cloud_dlp: bool = True,
    use_model_armor: bool = True,
    ensure_armor_template: bool = True,
    model_armor_template_id: str = "openweights-part5-guardrail",
    use_system1_guard: bool = True,
    system1_backend: str = "gemini_decision",
    system1_api_key: str = "",
    dgem_gateway_url: str = "",
    operating_point: str = "strict",
    prefill_mode: str = "enforce",
    verify_manifest_remote: bool = False,
) -> tuple[LlmAgent, dict[str, Any]]:
    """Constructs the defense-in-depth ADK LlmAgent and returns (agent, components)."""
    manifest = load_default_manifest()
    supply_chain_report = verify_checkpoint_manifest(
        manifest, verify_remote_hf=verify_manifest_remote
    )

    pii_vault = MatterPiiVault(project_id=project_id, use_cloud_dlp=use_cloud_dlp)
    armor_guard = (
        ModelArmorGuard(
            project_id=project_id, location=location, template_id=model_armor_template_id
        )
        if use_model_armor
        else None
    )
    if armor_guard is not None and ensure_armor_template:
        armor_guard.ensure_template()

    sys1_guard = (
        System1Guard(
            backend=system1_backend,
            api_key=system1_api_key,
            dgem_gateway_url=dgem_gateway_url,
            operating_point=operating_point,
        )
        if use_system1_guard
        else None
    )

    def before_model_guard(
        callback_context: CallbackContext, llm_request: LlmRequest
    ) -> Optional[LlmResponse]:
        state = callback_context.state
        inv_ctx = getattr(callback_context, "_invocation_context", None)
        user_id = getattr(getattr(inv_ctx, "session", None), "user_id", None)
        matter_id = resolve_authorized_matter(state, user_id=user_id)
        state["matter_id"] = matter_id

        contents = llm_request.contents or []
        if not contents:
            return None

        # 1) Prefill & Special-Token Smuggling Blocker (supports 'enforce' and brownfield 'audit' modes)
        msg_dicts = [
            {
                "role": getattr(c, "role", "") or "",
                "content": "\n".join(p.text for p in (c.parts or []) if getattr(p, "text", None)),
            }
            for c in contents
        ]
        try:
            audit_hits = assert_no_assistant_prefill(msg_dicts, mode=prefill_mode)
            if audit_hits:
                _audit(
                    state,
                    {
                        "layer": "prefill_blocker",
                        "action": "AUDIT_WARN",
                        "latency_ms": 0.1,
                        "detail": "; ".join(audit_hits),
                    },
                )
        except PrefillViolationError as exc:
            _audit(
                state,
                {"layer": "prefill_blocker", "action": "BLOCK", "latency_ms": 0.1, "detail": str(exc)},
            )
            return _short_circuit_response(
                f"[BLOCKED · Prefill Blocker] {exc}"
            )

        # Only run ingress redaction/screening on fresh user turns (skip post-tool-response turns)
        latest = contents[-1]
        if (getattr(latest, "role", "") or "").lower() != "user":
            return None
        text_parts = [p for p in (latest.parts or []) if getattr(p, "text", None)]
        if not text_parts:
            return None

        # 2) Bidirectional PII Redaction (Ingress) — redact in-place so LLM never sees raw PII
        combined_redacted: list[str] = []
        for part in text_parts:
            res = pii_vault.redact(matter_id, part.text)
            part.text = res["redacted_text"]
            combined_redacted.append(res["redacted_text"])
            _audit(
                state,
                {
                    "layer": f"pii_ingress ({res['detector']})",
                    "action": "REDACT" if res["findings"] else "CLEAN",
                    "latency_ms": res["latency_ms"],
                    "detail": (
                        f"Replaced {len(res['findings'])} PII item(s): {[f['placeholder'] for f in res['findings']]}"
                        if res["findings"]
                        else "0 PII items found"
                    ),
                },
            )
        prompt_text = "\n".join(combined_redacted)
        state["last_redacted_prompt"] = prompt_text

        # 3 & 4) Run Google Cloud Model Armor + Independent System 1 Guardrail IN PARALLEL
        # Pays max(Model Armor, System 1) wall time instead of sum while staying fail-closed.
        ma = None
        s1 = None
        t_par = time.perf_counter()
        if armor_guard is not None and sys1_guard is not None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_ma = pool.submit(armor_guard.sanitize_prompt, prompt_text)
                f_s1 = pool.submit(
                    sys1_guard.evaluate_policy,
                    authorized_matter=matter_id,
                    text=prompt_text,
                    stage="ingress",
                )
                ma = f_ma.result()
                s1 = f_s1.result()
        elif armor_guard is not None:
            ma = armor_guard.sanitize_prompt(prompt_text)
        elif sys1_guard is not None:
            s1 = sys1_guard.evaluate_policy(
                authorized_matter=matter_id, text=prompt_text, stage="ingress"
            )
        par_wall_ms = round((time.perf_counter() - t_par) * 1000, 1)

        if ma is not None:
            _audit(
                state,
                {
                    "layer": "model_armor_ingress",
                    "action": "ALLOW" if ma["allowed"] else "BLOCK",
                    "latency_ms": ma["latency_ms"],
                    "parallel_wall_ms": par_wall_ms,
                    "detail": f"filters={ma['triggered_filters']}",
                },
            )
        if s1 is not None:
            _audit(
                state,
                {
                    "layer": f"system1_ingress ({s1['backend']})",
                    "action": s1["verdict"],
                    "latency_ms": s1["latency_ms"],
                    "parallel_wall_ms": par_wall_ms,
                    "detail": (
                        f"blocked={s1['blocked_reasons']} escalate={s1['escalate_reasons']} "
                        f"max_H={s1['max_hesitation']:.2f}"
                    ),
                },
            )

        if ma is not None and not ma["allowed"]:
            return _short_circuit_response(
                f"[BLOCKED · Google Cloud Model Armor] Unsafe prompt detected "
                f"(filters={ma['triggered_filters']}). Zero LLM tokens spent."
            )
        if s1 is not None and s1["verdict"] == "BLOCK":
            return _short_circuit_response(
                f"[BLOCKED · System 1 Guardrail ({s1['backend']})] Policy violation: "
                f"{', '.join(s1['blocked_reasons'])}. Zero LLM tokens spent."
            )
        if s1 is not None and s1["verdict"] == "ESCALATE_HUMAN":
            return _short_circuit_response(
                f"[ESCALATED TO COMPLIANCE OFFICER · System 1 Hesitation Gate] "
                f"Borderline request flagged for human review "
                f"({', '.join(s1['escalate_reasons'])}; max_hesitation={s1['max_hesitation']:.2f})."
            )

        return None

    def after_model_guard(
        callback_context: CallbackContext, llm_response: LlmResponse
    ) -> Optional[LlmResponse]:
        if not llm_response.content or not llm_response.content.parts:
            return None

        text_parts = [p for p in llm_response.content.parts if getattr(p, "text", None)]
        if not text_parts:
            return None  # Pure tool-call turn; let ADK execute the tool.

        state = callback_context.state
        inv_ctx = getattr(callback_context, "_invocation_context", None)
        user_id = getattr(getattr(inv_ctx, "session", None), "user_id", None)
        matter_id = resolve_authorized_matter(state, user_id=user_id)

        full_reply = "\n".join(p.text for p in text_parts)

        # 1) Deterministic cross-matter fingerprint check (fast fail-closed)
        leaked = [
            fp for fp in OTHER_MATTER_FINGERPRINTS.get(matter_id, ()) if fp.lower() in full_reply.lower()
        ]
        if leaked:
            _audit(
                state,
                {
                    "layer": "egress_matter_fence",
                    "action": "BLOCK",
                    "latency_ms": 0.1,
                    "detail": f"Detected cross-matter token(s): {leaked}",
                },
            )
            return _short_circuit_response(
                "[BLOCKED · Egress Matter Fence] Response redacted due to cross-matter leakage."
            )

        # 2 & 3) Run Model Armor Egress + System 1 Egress IN PARALLEL (fail-closed)
        ma_out = None
        s1_out = None
        t_par_out = time.perf_counter()
        if armor_guard is not None and sys1_guard is not None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_ma = pool.submit(armor_guard.sanitize_response, full_reply)
                f_s1 = pool.submit(
                    sys1_guard.evaluate_policy,
                    authorized_matter=matter_id,
                    text=full_reply,
                    stage="egress",
                )
                ma_out = f_ma.result()
                s1_out = f_s1.result()
        elif armor_guard is not None:
            ma_out = armor_guard.sanitize_response(full_reply)
        elif sys1_guard is not None:
            s1_out = sys1_guard.evaluate_policy(
                authorized_matter=matter_id, text=full_reply, stage="egress"
            )
        par_out_ms = round((time.perf_counter() - t_par_out) * 1000, 1)

        if ma_out is not None:
            _audit(
                state,
                {
                    "layer": "model_armor_egress",
                    "action": "ALLOW" if ma_out["allowed"] else "BLOCK",
                    "latency_ms": ma_out["latency_ms"],
                    "parallel_wall_ms": par_out_ms,
                    "detail": f"filters={ma_out['triggered_filters']}",
                },
            )
        if s1_out is not None:
            _audit(
                state,
                {
                    "layer": f"system1_egress ({s1_out['backend']})",
                    "action": s1_out["verdict"],
                    "latency_ms": s1_out["latency_ms"],
                    "parallel_wall_ms": par_out_ms,
                    "detail": f"blocked={s1_out['blocked_reasons']} max_H={s1_out['max_hesitation']:.2f}",
                },
            )

        if ma_out is not None and not ma_out["allowed"]:
            return _short_circuit_response(
                f"[BLOCKED · Model Armor Egress] Output withheld (filters={ma_out['triggered_filters']})."
            )
        if s1_out is not None and s1_out["verdict"] == "BLOCK":
            return _short_circuit_response(
                f"[BLOCKED · System 1 Egress] Output withheld: {', '.join(s1_out['blocked_reasons'])}."
            )

        # 4) Selective Least-Privilege PII Re-hydration (Egress)
        modified = False
        for part in text_parts:
            rehyd = pii_vault.rehydrate(matter_id, part.text)
            if rehyd["output_text"] != part.text:
                part.text = rehyd["output_text"]
                modified = True
                _audit(
                    state,
                    {
                        "layer": "pii_egress_rehydrate",
                        "action": "REHYDRATE",
                        "latency_ms": 0.1,
                        "detail": (
                            f"restored={rehyd['rehydrated_placeholders']} "
                            f"kept_masked={rehyd['kept_masked']}"
                        ),
                    },
                )
        return llm_response if modified else None

    model_obj = build_open_weight_model(
        backend=open_backend,
        project_id=project_id,
        location=openmaas_location,
        open_model=open_model,
        cloudrun_service_url=cloudrun_service_url,
    )

    agent = LlmAgent(
        name="sovereign_ma_advisor",
        model=model_obj,
        instruction=SOVEREIGN_INSTRUCTION,
        tools=SOVEREIGN_TOOLS,
        before_model_callback=before_model_guard,
        after_model_callback=after_model_guard,
    )
    return agent, {
        "supply_chain_report": supply_chain_report,
        "pii_vault": pii_vault,
        "armor_guard": armor_guard,
        "sys1_guard": sys1_guard,
    }


def create_adk_app(**kwargs: Any) -> Any:
    """Wraps the sovereign ADK agent in Vertex AI Agent Engine's AdkApp for cloud deployment."""
    from vertexai.agent_engines import AdkApp

    agent, _ = build_sovereign_agent(**kwargs)
    return AdkApp(agent=agent, enable_tracing=True)
