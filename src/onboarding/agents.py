"""Agent runners. The orchestrator talks to agents through one method, so the same workflow runs against Microsoft
Foundry Agent Service or fully offline.

* `FoundryRunner` invokes versioned prompt agents in a Foundry project through the Responses API
  (azure-ai-projects 2.x). Authentication is Microsoft Entra ID only (DefaultAzureCredential): no keys.
* `OfflineRunner` simulates each agent deterministically from local data, and lets a scenario replace any agent's
  output with something a misbehaving model might return. That is how the guards are tested end to end.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from . import policy, tools
from .schema import parse_and_validate

AGENTS = ("intake", "research", "risk", "liaison")


class AgentRunner(Protocol):
    def run(self, agent: str, payload: dict[str, Any]) -> tuple[str, str]:
        """Run an agent on a JSON payload. Returns (raw model text, agent version)."""
        ...


def agent_name(agent: str, prefix: str | None = None) -> str:
    return f"{prefix or os.environ.get('AGENT_NAME_PREFIX', 'contoso-onboarding')}-{agent}"


class FoundryRunner:
    """Calls prompt agents created by `python -m onboarding provision`. Imports the SDK only when used."""

    def __init__(self, endpoint: str | None = None, versions: dict[str, str] | None = None, prefix: str | None = None):
        from azure.ai.projects import AIProjectClient  # noqa: PLC0415 - optional dependency
        from azure.identity import DefaultAzureCredential  # noqa: PLC0415

        self._project = AIProjectClient(endpoint=endpoint or os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=DefaultAzureCredential())
        self._openai = self._project.get_openai_client()
        self._versions = versions if versions is not None else json.loads(os.environ.get("AGENT_VERSIONS", "{}"))
        self._prefix = prefix

    def run(self, agent: str, payload: dict[str, Any]) -> tuple[str, str]:
        reference: dict[str, Any] = {"type": "agent_reference", "name": agent_name(agent, self._prefix)}
        if agent in self._versions:
            reference["version"] = self._versions[agent]  # pin the version that passed evaluation
        response = self._openai.responses.create(input=json.dumps(payload), extra_body={"agent_reference": reference})
        return response.output_text, reference.get("version", "latest")

    def close(self) -> None:
        self._openai.close()
        self._project.close()


class OfflineRunner:
    """A deterministic stand-in for each agent. `simulate` maps an agent to the exact output to return instead,
    or to a list of outputs returned on successive calls (to test retries)."""

    def __init__(self, simulate: dict[str, Any] | None = None):
        self._simulate = dict(simulate or {})
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def run(self, agent: str, payload: dict[str, Any]) -> tuple[str, str]:
        self.calls.append((agent, payload))
        if agent in self._simulate:
            sim = self._simulate[agent]
            if isinstance(sim, list):
                sim = sim.pop(0) if len(sim) > 1 else sim[0]
            return (sim if isinstance(sim, str) else json.dumps(sim)), "offline-simulated"
        return json.dumps(getattr(self, f"_{agent}")(payload)), "offline"

    @staticmethod
    def _intake(payload: dict[str, Any]) -> dict[str, Any]:
        raise LookupError("Offline mode does not read free text: give the intake output in the scenario's simulate.intake.")

    @staticmethod
    def _research(payload: dict[str, Any]) -> dict[str, Any]:
        found = tools.authoritative_research(payload["supplier_name"])
        found.pop("legal_name")
        return found

    @staticmethod
    def _risk(payload: dict[str, Any]) -> dict[str, Any]:
        text = " ".join(d["content"] for d in payload["documents"]).lower()
        covered = {check for check, words in EVIDENCE_KEYWORDS.items() if any(w in text for w in words)}
        findings = []
        for check in payload["required_checks"]:
            cite = {"policy_id": policy.CHECKS[check]["policy_id"], "clause": policy.CHECKS[check]["clause"]}
            if check == "register":
                ok = payload["research"]["register"]["status"] == "active"
                findings.append({"check": check, "status": "met" if ok else "not_met", "evidence": "Company register.", "citation": cite})
            elif check == "sanctions":
                ok = payload["research"]["sanctions"]["status"] == "clear"
                findings.append({"check": check, "status": "met" if ok else "not_met", "evidence": "Sanctions screen.", "citation": cite})
            elif check in covered:
                findings.append({"check": check, "status": "met", "evidence": "Supplier document provided.", "citation": cite})
            else:
                findings.append({"check": check, "status": "unknown", "evidence": "No evidence provided yet.", "citation": None})
        return {"findings": findings, "recommended_tier": payload["policy_tier"], "rationale": "Offline analyst: evidence mapped to required checks."}

    @staticmethod
    def _liaison(payload: dict[str, Any]) -> dict[str, Any]:
        items = [EVIDENCE_ITEMS[c] for c in payload["evidence_needed"]]
        body = (
            f"Hello,\n\nThank you for your interest in working with Contoso. To complete our supplier set-up for "
            f"{payload['supplier_name']}, please send the following:\n\n" + "\n".join(f"- {i}" for i in items) +
            "\n\nIf anything is unclear, reply to this email and we will help.\n\nKind regards,\nContoso Procurement"
        )
        return {"subject": f"Contoso supplier set-up: information needed from {payload['supplier_name']}", "body": body, "requested_items": items}


EVIDENCE_KEYWORDS = {
    "insurance": ("certificate of currency",),
    "ethical_sourcing": ("supplier code of conduct",),
    "information_security": ("iso/iec 27001", "soc 2 type 2"),
    "privacy": ("personal information will be stored",),
    "financial": ("audited financial statements",),
    "operational_resilience": ("business continuity plan",),
}

EVIDENCE_ITEMS = {
    "insurance": "A current certificate of currency for public liability and professional indemnity insurance",
    "ethical_sourcing": "Your signed acknowledgement of the Contoso Supplier Code of Conduct",
    "information_security": "Your most recent independent information security assessment or certification",
    "privacy": "A description of where personal information will be stored and accessed, and by whom",
    "financial": "Your last two years of audited financial statements",
    "operational_resilience": "Your business continuity plan summary and most recent test results",
    "register": "Your company registration details",
    "sanctions": "Your full legal name and country of incorporation",
}


def parse(agent: str, text: str) -> dict[str, Any]:
    return parse_and_validate(agent, text)
