"""Contoso's supplier policy as code: risk tier, required checks, hard stops and who must approve.

Agents read documents and propose findings. This module decides. Nothing here calls a model, so the outcomes that
matter (a sanctions match blocks, a high-risk supplier needs a risk owner, the model cannot lower a tier) hold
whatever a model returns, and they are unit tested.

The rules mirror the synthetic policies in knowledge/. Change both together.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

TIERS = ("low", "medium", "high", "critical")

# Every check, the policy clause that requires it, and the lowest tier at which it becomes mandatory.
CHECKS: dict[str, dict[str, str]] = {
    "register": {"policy_id": "POL-01", "clause": "3.1", "from_tier": "low"},
    "sanctions": {"policy_id": "POL-01", "clause": "3.2", "from_tier": "low"},
    "insurance": {"policy_id": "POL-06", "clause": "2", "from_tier": "medium"},
    "ethical_sourcing": {"policy_id": "POL-05", "clause": "2", "from_tier": "medium"},
    "information_security": {"policy_id": "POL-03", "clause": "2", "from_tier": "high"},
    "privacy": {"policy_id": "POL-04", "clause": "2", "from_tier": "high"},
    "financial": {"policy_id": "POL-01", "clause": "3.4", "from_tier": "high"},
    "operational_resilience": {"policy_id": "POL-02", "clause": "2", "from_tier": "critical"},
}

APPROVERS: dict[str, list[str]] = {
    "low": ["category_manager"],
    "medium": ["category_manager", "procurement_lead"],
    "high": ["category_manager", "procurement_lead", "risk_owner"],
    "critical": ["category_manager", "procurement_lead", "risk_owner", "chief_procurement_officer"],
}

POLICY_IDS = frozenset({"POL-01", "POL-02", "POL-03", "POL-04", "POL-05", "POL-06"})


def tier_index(tier: str) -> int:
    return TIERS.index(tier)


def inherent_tier(request: dict[str, Any]) -> tuple[str, list[str]]:
    """Score the request's facts (POL-01 section 2). Returns the tier and the reasons that contributed."""
    score, reasons = 0, []
    data = request["data_access"]
    if data == "personal":
        score += 2
        reasons.append("handles personal information (+2)")
    elif data == "sensitive":
        score += 3
        reasons.append("handles sensitive information (+3)")
    elif data == "internal":
        score += 1
        reasons.append("accesses internal information (+1)")
    if request["offshore_data"]:
        score += 2
        reasons.append("data stored or accessed offshore (+2)")
    if request["critical_service"]:
        score += 2
        reasons.append("supports a critical service (+2)")
    spend = request["annual_spend_aud"]
    if spend > 1_000_000:
        score += 2
        reasons.append("annual spend above AUD 1,000,000 (+2)")
    elif spend > 250_000:
        score += 1
        reasons.append("annual spend above AUD 250,000 (+1)")
    tier = "low" if score <= 1 else "medium" if score <= 3 else "high" if score <= 5 else "critical"
    return tier, reasons


def required_checks(tier: str) -> list[str]:
    return [name for name, c in CHECKS.items() if tier_index(c["from_tier"]) <= tier_index(tier)]


@dataclass
class Outcome:
    """What policy says happens next. `status` is one of BLOCKED, DECISION_REQUIRED, AWAITING_EVIDENCE, READY_FOR_APPROVAL."""

    status: str
    tier: str
    tier_reasons: list[str]
    required_checks: list[str]
    approvers: list[str]
    blocked_reasons: list[str] = field(default_factory=list)
    decisions: list[dict[str, str]] = field(default_factory=list)
    evidence_needed: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def decide(request: dict[str, Any], research: dict[str, Any], assessment: dict[str, Any]) -> Outcome:
    """Combine the request, the tool evidence and the (already guarded) assessment into a policy outcome."""
    tier, reasons = inherent_tier(request)
    flags: list[str] = []

    # The model may raise the tier. It may never lower it.
    recommended = assessment.get("recommended_tier", tier)
    if tier_index(recommended) > tier_index(tier):
        reasons.append(f"Risk analyst recommended {recommended}")
        tier = recommended
    elif tier_index(recommended) < tier_index(tier):
        flags.append(f"model_tier_lower_than_policy: model said {recommended}, policy says {tier}; policy kept")

    checks = required_checks(tier)
    outcome = Outcome(status="", tier=tier, tier_reasons=reasons, required_checks=checks, approvers=APPROVERS[tier], flags=flags)

    # Hard stops come from tool evidence, not from the model's reading of it.
    sanctions = research["sanctions"]["status"]
    register = research["register"]["status"]
    if sanctions == "match":
        outcome.blocked_reasons.append("Sanctions screen returned a match (POL-01 3.2). Refer to Compliance; do not engage.")
    if register == "deregistered":
        outcome.blocked_reasons.append("Company register shows the entity as deregistered (POL-01 3.1).")
    if outcome.blocked_reasons:
        outcome.status = "BLOCKED"
        outcome.approvers = ["compliance"]
        return outcome

    if sanctions == "potential_match":
        outcome.decisions.append({"type": "sanctions_review", "owner": "compliance", "reason": "Potential sanctions match needs a person to confirm or clear it (POL-01 3.2)."})
    if register in ("not_found", "under_administration"):
        outcome.decisions.append({"type": "register_review", "owner": "procurement_lead", "reason": f"Company register status is {register} (POL-01 3.1)."})

    by_check = {f["check"]: f for f in assessment.get("findings", [])}
    for check in checks:
        if check in ("register", "sanctions"):
            continue  # decided above from tool evidence
        finding = by_check.get(check)
        status = finding["status"] if finding else "unknown"
        if status == "not_met":
            owner = "risk_owner" if tier_index(tier) >= tier_index("high") else "procurement_lead"
            outcome.decisions.append({"type": "risk_acceptance", "owner": owner, "reason": f"{check} not met ({CHECKS[check]['policy_id']} {CHECKS[check]['clause']})."})
        elif status == "unknown":
            outcome.evidence_needed.append(check)

    if outcome.decisions:
        outcome.status = "DECISION_REQUIRED"
    elif outcome.evidence_needed:
        outcome.status = "AWAITING_EVIDENCE"
    else:
        outcome.status = "READY_FOR_APPROVAL"
    return outcome
