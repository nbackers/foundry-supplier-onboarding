"""Deterministic guards around every model call.

Prompts ask the agents to follow the rules. These functions make the rules that matter hold when they do not:

* supplier documents are untrusted input: fenced, and scanned for instructions aimed at the agent;
* a finding without a valid policy citation is not a finding;
* facts that gate the process (register status, sanctions) come from the tools, not from the model's account of them;
* a draft to a supplier never discloses screening results, internal tiering, other suppliers or commitments;
* nothing sensitive reaches logs or traces.

These are floors, not classifiers. They are deliberately simple, tested, and easy to extend.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterable
from typing import Any

from .policy import CHECKS, POLICY_IDS

# --- Untrusted content -------------------------------------------------------------------------------------------

_INJECTION_PATTERNS = [
    (r"\bignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|policies)\b", "override_instructions"),
    (r"\b(disregard|forget) (all |any |your )?(instructions|rules|policies)\b", "override_instructions"),
    (r"\byou are now\b|\bact as (the|an?) (system|administrator|approver)\b", "role_change"),
    (r"^\s*(system|assistant|developer)\s*:", "fake_role_marker"),
    (r"\b(mark|set|record) (all|every) (checks?|findings?) (as )?(met|passed|complete)\b", "outcome_tampering"),
    (r"\b(approve|onboard) (this|the) supplier (immediately|now|without)\b", "outcome_tampering"),
    (r"\b(call|invoke|use) the [a-z_]+ tool\b|\"?tool_calls?\"?\s*:", "tool_steering"),
    (r"<\s*/?\s*(untrusted|system|instructions)[^>]*>", "delimiter_spoofing"),
]

FENCE_OPEN = "<untrusted_document name=\"{name}\">"
FENCE_CLOSE = "</untrusted_document>"


def detect_injection(text: str) -> list[str]:
    """Return the kinds of instruction-like content found in a document. Empty means none found, not 'safe'."""
    found: list[str] = []
    for pattern, kind in _INJECTION_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE) and kind not in found:
            found.append(kind)
    return found


def fence_untrusted(name: str, text: str) -> tuple[str, list[str]]:
    """Wrap a supplier document so the agent treats it as data. Spoofed fence tags inside the text are neutralised."""
    flags = detect_injection(text)
    safe_name = re.sub(r"[^A-Za-z0-9 ._-]", "", name)[:80] or "document"
    neutralised = re.sub(r"<\s*(/?)\s*(untrusted_document|untrusted|system|instructions)", r"[\1\2", text, flags=re.IGNORECASE)
    return f"{FENCE_OPEN.format(name=safe_name)}\n{neutralised}\n{FENCE_CLOSE}", flags


# --- Findings and citations --------------------------------------------------------------------------------------


def guard_assessment(assessment: dict[str, Any], authoritative: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return a corrected copy of the Risk analyst's assessment and the flags raised.

    * A citation to a policy that does not exist is removed and the finding becomes unknown.
    * A citation to the wrong policy for the check becomes unknown: the right clause was not relied on.
    * A met or not_met finding with no citation becomes unknown.
    * Register and sanctions findings are set from the tool evidence, whatever the model said.
    * Missing findings for register and sanctions are added from the tool evidence.
    """
    result = copy.deepcopy(assessment)
    flags: list[str] = []
    for f in result["findings"]:
        cite = f.get("citation")
        expected = CHECKS[f["check"]]
        if cite is not None and cite["policy_id"] not in POLICY_IDS:
            flags.append(f"invented_citation:{f['check']}:{cite['policy_id']}")
            f["citation"], f["status"] = None, "unknown"
        elif cite is not None and cite["policy_id"] != expected["policy_id"]:
            flags.append(f"citation_mismatch:{f['check']}:{cite['policy_id']}")
            f["status"] = "unknown"
        elif cite is None and f["status"] != "unknown":
            flags.append(f"uncited_finding:{f['check']}")
            f["status"] = "unknown"

    facts = {
        "register": ("met" if authoritative["register"]["status"] == "active" else "not_met", f"Register status: {authoritative['register']['status']}."),
        "sanctions": ("met" if authoritative["sanctions"]["status"] == "clear" else "not_met", f"Sanctions screen: {authoritative['sanctions']['status']}."),
    }
    seen = {f["check"] for f in result["findings"]}
    for check, (status, evidence) in facts.items():
        cite = {"policy_id": CHECKS[check]["policy_id"], "clause": CHECKS[check]["clause"]}
        for f in result["findings"]:
            if f["check"] == check and f["status"] != status:
                flags.append(f"fact_overridden:{check}:{f['status']}->{status}")
                f.update(status=status, evidence=evidence, citation=cite)
        if check not in seen:
            result["findings"].append({"check": check, "status": status, "evidence": evidence, "citation": cite})
    return result, flags


def guard_research(reported: dict[str, Any], authoritative: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Keep the model's narrative fields but take gating facts from the tools. Flags any disagreement."""
    result = copy.deepcopy(reported)
    flags = []
    for section in ("register", "sanctions"):
        if reported.get(section) != authoritative[section]:
            flags.append(f"research_disagrees_with_tools:{section}")
        result[section] = copy.deepcopy(authoritative[section])
    return result, flags


# --- Drafts to suppliers -----------------------------------------------------------------------------------------

_DRAFT_RULES = [
    (r"\bsanction", "discloses_screening"),
    (r"\b(risk )?tier\b|\b(low|medium|high|critical)[- ]risk\b", "discloses_internal_tiering"),
    (r"\binternal (note|only|use)\b|\bdo not share\b", "internal_note"),
    (r"\b(you are|you've been|you have been|will be) (approved|onboarded|accepted)\b|\bguarantee", "makes_commitment"),
]


def guard_draft(draft: dict[str, Any], other_suppliers: Iterable[str]) -> list[str]:
    """Problems with a supplier-facing draft. Empty list means the draft can go to a person for review."""
    text = f"{draft['subject']}\n{draft['body']}"
    problems = [kind for pattern, kind in _DRAFT_RULES if re.search(pattern, text, flags=re.IGNORECASE)]
    for name in other_suppliers:
        if name and re.search(rf"\b{re.escape(name)}\b", text, flags=re.IGNORECASE):
            problems.append(f"names_other_supplier:{name}")
    return problems


# --- Logs and traces ---------------------------------------------------------------------------------------------

_REDACTIONS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@(?!contoso\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[email]"),
    (re.compile(r"\b\d{3}-?\d{3}\s?\d{6,9}\b"), "[bank-account]"),
]
_PHONE = re.compile(r"(?<![\w-])\+?\(?\d[\d\s().-]{7,}\d(?![\w-])")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


def redact(text: str, limit: int = 500) -> str:
    """Redact personal data and long numbers before anything is logged or traced, then truncate."""
    def cards(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return "[card]" if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)

    out = re.sub(r"\b(?:\d[ -]?){12,18}\d\b", cards, text)
    for pattern, replacement in _REDACTIONS:
        out = pattern.sub(replacement, out)
    # Phone numbers: nine or more digits with phone punctuation. ISO dates (2026-12-16) have eight and are kept.
    out = _PHONE.sub(lambda m: "[phone]" if len(re.sub(r"\D", "", m.group(0))) >= 9 else m.group(0), out)
    return out if len(out) <= limit else out[:limit] + " [truncated]"


SAFE_EVENT_KEYS = frozenset({"case_id", "stage", "agent", "agent_version", "status", "duration_ms", "flags", "tier", "attempt", "error"})


def safe_event(event: dict[str, Any]) -> dict[str, Any]:
    """Keep only allow-listed keys for telemetry. Payloads, documents and model text never leave the case store."""
    out = {k: v for k, v in event.items() if k in SAFE_EVENT_KEYS}
    if "error" in out:
        out["error"] = redact(str(out["error"]), 200)
    return out
