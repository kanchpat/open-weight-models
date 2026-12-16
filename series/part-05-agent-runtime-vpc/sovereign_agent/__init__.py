"""Part 5 Sovereign & Matter-Isolated ADK Agent package."""

from __future__ import annotations

from typing import Any

from .guardrails import (
    EGRESS_GUARD_QUESTIONS,
    INGRESS_GUARD_QUESTIONS,
    OPERATING_POINTS,
    MatterPiiVault,
    ModelArmorGuard,
    PrefillViolationError,
    SupplyChainViolationError,
    System1Guard,
    assert_no_assistant_prefill,
    binary_shannon_hesitation,
    load_default_manifest,
    sha256_file,
    verify_checkpoint_manifest,
)

_AGENT_EXPORTS = {
    "MATTERS",
    "SOVEREIGN_TOOLS",
    "build_open_weight_model",
    "build_sovereign_agent",
    "create_adk_app",
}


def __getattr__(name: str) -> Any:
    if name in _AGENT_EXPORTS:
        from . import agent as _agent

        return getattr(_agent, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "EGRESS_GUARD_QUESTIONS",
    "INGRESS_GUARD_QUESTIONS",
    "MATTERS",
    "OPERATING_POINTS",
    "SOVEREIGN_TOOLS",
    "MatterPiiVault",
    "ModelArmorGuard",
    "PrefillViolationError",
    "SupplyChainViolationError",
    "System1Guard",
    "assert_no_assistant_prefill",
    "binary_shannon_hesitation",
    "build_open_weight_model",
    "build_sovereign_agent",
    "create_adk_app",
    "load_default_manifest",
    "sha256_file",
    "verify_checkpoint_manifest",
]
