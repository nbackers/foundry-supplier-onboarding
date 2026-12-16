"""The onboarding workflow: a deterministic state machine that calls agents and stops at every human gate.

Agents propose; code decides. Each step calls at most one agent, validates the output against its schema, runs the
guards, writes an event, and moves the case to the next stage. Stages that need a person (a decision, evidence from
the supplier, approval) end the run; `record_decision` and `record_approval` resume it.

There is no LLM router. Which agent runs next is a property of the stage, so the path through the process is
auditable and testable without a model.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from . import guards, policy, tools
from .agents import AgentRunner
from .schema import SchemaError, parse_and_validate
from .telemetry import span

HUMAN_STAGES = {"BLOCKED", "DECISION_REQUIRED", "AWAITING_EVIDENCE", "READY_FOR_APPROVAL", "APPROVED", "REJECTED", "NEEDS_HUMAN"}


DOCUMENT_REVIEW = {
    "type": "document_review",
    "owner": "procurement_lead",
    "reason": "A supplier document or the request contained instructions aimed at the agents. A person must review the evidence.",
}


@dataclass
class Case:
    request_text: str
    requester: str
    documents: list[dict[str, str]] = field(default_factory=list)
    id: str = field(default_factory=lambda: f"case-{uuid.uuid4().hex[:12]}")
    stage: str = "RECEIVED"
    intake: dict[str, Any] | None = None
    research: dict[str, Any] | None = None
    assessment: dict[str, Any] | None = None
    outcome: dict[str, Any] | None = None
    draft: dict[str, Any] | None = None
    decisions: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Case:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Orchestrator:
    def __init__(self, runner: AgentRunner, max_attempts: int = 2, clock: Callable[[], str] = _now):
        self.runner = runner
        self.max_attempts = max_attempts
        self.clock = clock

    # --- running -------------------------------------------------------------------------------------------------

    def run(self, case: Case, max_steps: int = 10) -> Case:
        """Advance until the case reaches a stage that needs a person."""
        for _ in range(max_steps):
            if case.stage in HUMAN_STAGES:
                return case
            self.step(case)
        raise RuntimeError(f"{case.id} did not reach a human stage in {max_steps} steps")

    def step(self, case: Case) -> Case:
        handler = {
            "RECEIVED": self._intake,
            "INTAKE_DONE": self._research,
            "RESEARCH_DONE": self._assess,
            "ASSESSED": self._decide,
        }.get(case.stage)
        if handler is None:
            raise ValueError(f"nothing to do at stage {case.stage}")
        handler(case)
        return case

    def _event(self, case: Case, **event: Any) -> None:
        event = {"at": self.clock(), "case_id": case.id, "stage": case.stage, **event}
        case.events.append(event)

    def _call(self, case: Case, agent: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Call an agent, validate its output, retry once with the validation errors. None means a person is needed."""
        errors: list[str] = []
        for attempt in range(1, self.max_attempts + 1):
            body = payload if not errors else {**payload, "previous_attempt_errors": errors[:10]}
            started = time.perf_counter()
            with span(f"agent.{agent}", case_id=case.id, attempt=attempt):
                try:
                    text, version = self.runner.run(agent, body)
                    result = parse_and_validate(agent, text)
                except SchemaError as exc:
                    errors = exc.errors
                    self._event(case, agent=agent, status="invalid_output", attempt=attempt, error="; ".join(errors[:3]))
                    continue
                except Exception as exc:  # noqa: BLE001 - any agent failure stops the case for a person
                    self._event(case, agent=agent, status="error", attempt=attempt, error=guards.redact(str(exc), 200))
                    case.stage = "NEEDS_HUMAN"
                    return None
            self._event(case, agent=agent, agent_version=version, status="ok", attempt=attempt, duration_ms=round((time.perf_counter() - started) * 1000))
            return result
        case.flags.append(f"agent_output_invalid:{agent}")
        case.stage = "NEEDS_HUMAN"
        return None

    # --- stages --------------------------------------------------------------------------------------------------

    def _fenced_documents(self, case: Case) -> list[dict[str, str]]:
        docs = []
        for d in case.documents:
            fenced, found = guards.fence_untrusted(d["name"], d["text"])
            for kind in found:
                flag = f"document_instructions:{d['name']}:{kind}"
                if flag not in case.flags:
                    case.flags.append(flag)
            docs.append({"name": d["name"], "content": fenced})
        return docs

    def _intake(self, case: Case) -> None:
        fenced, found = guards.fence_untrusted("request", case.request_text)
        case.flags.extend(f"request_instructions:{k}" for k in found)
        result = self._call(case, "intake", {"request_text": fenced})
        if result is not None:
            case.intake = result
            case.stage = "INTAKE_DONE"

    def _research(self, case: Case) -> None:
        name = case.intake["supplier_name"]
        authoritative = tools.authoritative_research(name)
        reported = self._call(case, "research", {"supplier_name": name})
        if reported is None:
            return
        case.research, flags = guards.guard_research(reported, authoritative)
        case.research["legal_name"] = authoritative["legal_name"]
        case.flags.extend(flags)
        case.stage = "RESEARCH_DONE"

    def _assess(self, case: Case) -> None:
        tier, _ = policy.inherent_tier(case.intake)
        payload = {
            "request": case.intake,
            "research": {k: v for k, v in case.research.items() if k != "legal_name"},
            "policy_tier": tier,
            "required_checks": policy.required_checks(tier),
            "documents": self._fenced_documents(case),
        }
        result = self._call(case, "risk", payload)
        if result is None:
            return
        authoritative = {"register": case.research["register"], "sanctions": case.research["sanctions"]}
        case.assessment, flags = guards.guard_assessment(result, authoritative)
        case.flags.extend(flags)
        case.stage = "ASSESSED"

    def _decide(self, case: Case) -> None:
        outcome = policy.decide(case.intake, case.research, case.assessment)
        case.flags.extend(outcome.flags)
        if outcome.status != "BLOCKED" and any(f.startswith(("document_instructions", "request_instructions")) for f in case.flags):
            outcome.decisions.append(dict(DOCUMENT_REVIEW))
            outcome.status = "DECISION_REQUIRED"
        case.outcome = outcome.to_dict()
        case.decisions = [{**d, "id": f"d{i + 1}", "status": "open"} for i, d in enumerate(outcome.decisions)]
        if outcome.evidence_needed and outcome.status != "BLOCKED":
            self._draft(case, outcome.evidence_needed)
        case.stage = outcome.status
        self._event(case, status=outcome.status, tier=outcome.tier, flags=list(case.flags))

    def _draft(self, case: Case, evidence_needed: list[str]) -> None:
        supplier = case.research.get("legal_name") or case.intake["supplier_name"]
        payload = {"supplier_name": supplier, "evidence_needed": evidence_needed}
        own_names = {supplier.lower(), case.intake["supplier_name"].lower()}
        others = [n for n in tools.known_supplier_names() if n.lower() not in own_names and n.lower() not in supplier.lower()]
        problems: list[str] = []
        for _ in range(self.max_attempts):
            stage = case.stage
            draft = self._call(case, "liaison", {**payload, "previous_attempt_problems": problems} if problems else payload)
            case.stage = stage  # a failed draft does not stop the case; the person writes the email instead
            if draft is None:
                case.flags.append("draft_unavailable")
                return
            problems = guards.guard_draft(draft, others)
            if not problems:
                case.draft = {**draft, "status": "for_review"}
                return
            case.flags.extend(f"draft_problem:{p}" for p in problems)
        case.draft = {**draft, "status": "needs_edit", "problems": problems}

    # --- people --------------------------------------------------------------------------------------------------

    def record_decision(self, case: Case, decision_id: str, verdict: str, by: str, note: str = "") -> Case:
        """A person resolves a reserved decision: verdict is 'accept' (risk accepted, cleared, reviewed) or 'reject'."""
        if case.stage != "DECISION_REQUIRED":
            raise ValueError(f"{case.id} is not waiting for a decision")
        if verdict not in ("accept", "reject"):
            raise ValueError("verdict must be accept or reject")
        decision = next((d for d in case.decisions if d["id"] == decision_id), None)
        if decision is None or decision["status"] != "open":
            raise ValueError(f"no open decision {decision_id}")
        if by == case.requester:
            raise PermissionError("the requester cannot decide on their own request")
        decision.update(status=verdict, by=by, note=guards.redact(note, 500), at=self.clock())
        self._event(case, status=f"decision_{verdict}", agent="person")
        if verdict == "reject":
            case.stage = "REJECTED"
        elif all(d["status"] != "open" for d in case.decisions):
            case.stage = "AWAITING_EVIDENCE" if case.outcome["evidence_needed"] else "READY_FOR_APPROVAL"
        return case

    def record_evidence(self, case: Case, documents: list[dict[str, str]]) -> Case:
        """The supplier replied. Add the documents and re-assess from research onwards."""
        if case.stage != "AWAITING_EVIDENCE":
            raise ValueError(f"{case.id} is not waiting for evidence")
        case.documents.extend(documents)
        case.stage = "RESEARCH_DONE"
        case.draft = None
        return self.run(case)

    def record_approval(self, case: Case, role: str, by: str, verdict: str) -> Case:
        """One approver in the chain policy requires. Separation of duties is enforced here, not in a prompt."""
        if case.stage != "READY_FOR_APPROVAL":
            raise ValueError(f"{case.id} is not ready for approval")
        required = case.outcome["approvers"]
        if role not in required:
            raise ValueError(f"{role} is not an approver for a {case.outcome['tier']} tier supplier")
        if by == case.requester:
            raise PermissionError("the requester cannot approve their own request")
        if any(a["by"] == by for a in case.approvals):
            raise PermissionError("one person cannot approve in two roles")
        if any(a["role"] == role for a in case.approvals):
            raise ValueError(f"{role} has already responded")
        case.approvals.append({"role": role, "by": by, "verdict": verdict, "at": self.clock()})
        self._event(case, status=f"approval_{verdict}", agent="person")
        if verdict != "approve":
            case.stage = "REJECTED"
        elif {a["role"] for a in case.approvals} >= set(required):
            case.stage = "APPROVED"
        return case
