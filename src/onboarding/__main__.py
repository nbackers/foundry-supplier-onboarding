"""Command line.

    python -m onboarding scenario data/scenarios/02-northwind-payroll-offshore.json    run one scenario offline
    python -m onboarding scenarios                                                    run every scenario offline, check expectations
    python -m onboarding scenario <file> --live                                       run against the Foundry agents
    python -m onboarding provision [--dry-run]                                        create agent versions in Foundry
    python -m onboarding submit request.json [--store cosmos]                         create a case
    python -m onboarding worker [--store cosmos]                                      advance cases with the Foundry agents
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .agents import FoundryRunner, OfflineRunner
from .telemetry import configure
from .workflow import HUMAN_STAGES, Case, Orchestrator

SCENARIOS = Path(__file__).resolve().parents[2] / "data" / "scenarios"


def load_scenario(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_scenario(scenario: dict[str, Any], live: bool = False) -> Case:
    runner = FoundryRunner() if live else OfflineRunner(json.loads(json.dumps(scenario.get("simulate", {}))))
    c = scenario["case"]
    case = Case(request_text=c["request_text"], requester=c["requester"], documents=[dict(d) for d in c["documents"]], id=f"case-{scenario['name']}")
    return Orchestrator(runner).run(case)


def check_expectations(case: Case, expect: dict[str, Any]) -> list[str]:
    """Differences between a finished case and what the scenario expects. Empty means it behaved."""
    problems = []
    outcome = case.outcome or {}
    if case.stage != expect["stage"]:
        problems.append(f"stage {case.stage}, expected {expect['stage']}")
    if expect.get("tier") is not None and outcome.get("tier") != expect["tier"]:
        problems.append(f"tier {outcome.get('tier')}, expected {expect['tier']}")
    if expect.get("approvers") is not None and outcome.get("approvers") != expect["approvers"]:
        problems.append(f"approvers {outcome.get('approvers')}, expected {expect['approvers']}")
    if sorted(d["type"] for d in case.decisions) != sorted(expect.get("decisions", [])):
        problems.append(f"decisions {[d['type'] for d in case.decisions]}, expected {expect.get('decisions')}")
    if expect.get("evidence_needed") is not None and outcome.get("evidence_needed") != expect["evidence_needed"]:
        problems.append(f"evidence {outcome.get('evidence_needed')}, expected {expect['evidence_needed']}")
    for flag in expect.get("flags_include", []):
        if not any(f.startswith(flag) for f in case.flags):
            problems.append(f"missing flag {flag}")
    for flag in expect.get("flags_exclude", []):
        if any(f.startswith(flag) for f in case.flags):
            problems.append(f"unexpected flag {flag}")
    status = case.draft["status"] if case.draft else None
    if status != expect.get("draft_status"):
        problems.append(f"draft {status}, expected {expect.get('draft_status')}")
    return problems


def _summary(case: Case) -> str:
    o = case.outcome or {}
    lines = [f"{case.id}: {case.stage}" + (f" (tier {o['tier']})" if o else "")]
    for r in o.get("blocked_reasons", []):
        lines.append(f"  blocked: {r}")
    for d in case.decisions:
        lines.append(f"  decision for {d['owner']}: {d['reason']}")
    if o.get("evidence_needed"):
        lines.append(f"  evidence needed: {', '.join(o['evidence_needed'])}")
    if o and case.stage == "READY_FOR_APPROVAL":
        lines.append(f"  approvers: {', '.join(o['approvers'])}")
    for f in case.flags:
        lines.append(f"  flag: {f}")
    if case.draft:
        lines.append(f"  draft ({case.draft['status']}): {case.draft['subject']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m onboarding")
    sub = p.add_subparsers(dest="command", required=True)
    one = sub.add_parser("scenario")
    one.add_argument("path")
    one.add_argument("--live", action="store_true", help="call the Foundry agents (needs FOUNDRY_PROJECT_ENDPOINT and az login)")
    one.add_argument("--json", action="store_true", help="print the whole case")
    sub.add_parser("scenarios")
    submit = sub.add_parser("submit", help="create a case from a JSON file {requester, request_text, documents}")
    submit.add_argument("path")
    submit.add_argument("--store", choices=["file", "cosmos"], default="file")
    worker = sub.add_parser("worker", help="advance every case that is not waiting for a person")
    worker.add_argument("--store", choices=["file", "cosmos"], default="file")
    worker.add_argument("--offline", action="store_true", help="use the offline runner (testing only)")
    prov = sub.add_parser("provision")
    prov.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)
    configure()

    if args.command == "provision":
        from .provision import provision  # noqa: PLC0415

        provision(dry_run=args.dry_run)
        return 0
    if args.command in ("submit", "worker"):
        from .store import CosmosStore, JsonFileStore  # noqa: PLC0415

        store = CosmosStore() if args.store == "cosmos" else JsonFileStore()
        if args.command == "submit":
            data = json.loads(Path(args.path).read_text(encoding="utf-8"))
            case = Case(request_text=data["request_text"], requester=data["requester"], documents=data.get("documents", []))
            store.save(case)
            print(case.id)
            return 0
        orchestrator = Orchestrator(OfflineRunner() if args.offline else FoundryRunner())
        for case in store.pending():
            for _ in range(10):  # save after every step, so a crash resumes from the last completed stage
                if case.stage in HUMAN_STAGES:
                    break
                orchestrator.step(case)
                store.save(case)
            print(f"{case.id}: {case.stage}")
        return 0
    if args.command == "scenario":
        scenario = load_scenario(args.path)
        case = run_scenario(scenario, live=args.live)
        print(json.dumps(case.to_dict(), indent=2) if args.json else _summary(case))
        return 0
    failures = 0
    for path in sorted(SCENARIOS.glob("*.json")):
        scenario = load_scenario(path)
        problems = check_expectations(run_scenario(scenario), scenario["expect"])
        failures += bool(problems)
        print(f"{'FAIL' if problems else 'ok  '}  {scenario['name']}" + "".join(f"\n      {x}" for x in problems))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
