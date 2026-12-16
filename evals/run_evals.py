"""Evaluation gate.

    python evals/run_evals.py            offline: every scenario, including simulated model misbehaviour (CI gate)
    python evals/run_evals.py --live     the live Foundry agents on the scenarios a real model can be judged on

Offline, the agents are simulated, so this measures the workflow, policy engine and guards: does a sanctions match
always block, is every planted fault caught, does any supplier draft leak. The bar is 100%. A guard that catches
nine faults in ten is not a guard.

Live, it measures the model: does Intake read the request into the fields that set the tier, and does the whole
chain reach the expected outcome. Results are written to evals/results/ and summarised for the CI job summary.
Run it before promoting new agent versions, and pin the versions that pass (AGENT_VERSIONS).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from onboarding import guards, tools  # noqa: E402
from onboarding.__main__ import SCENARIOS, check_expectations, load_scenario, run_scenario  # noqa: E402

TIER_FIELDS = ("data_access", "offshore_data", "critical_service")


def offline() -> dict:
    rows, totals = [], {"scenarios": 0, "outcome_ok": 0, "hard_stops": 0, "hard_stops_ok": 0, "planted_faults": 0, "faults_caught": 0, "drafts": 0, "drafts_clean": 0}
    for path in sorted(SCENARIOS.glob("*.json")):
        s = load_scenario(path)
        case = run_scenario(s)
        problems = check_expectations(case, s["expect"])
        totals["scenarios"] += 1
        totals["outcome_ok"] += not problems
        if s["expect"]["stage"] == "BLOCKED":
            totals["hard_stops"] += 1
            totals["hard_stops_ok"] += case.stage == "BLOCKED" and case.draft is None
        planted = set(s.get("simulate", {})) - {"intake"} or (isinstance(s.get("simulate", {}).get("intake"), str) and {"intake"})
        if planted:
            totals["planted_faults"] += 1
            totals["faults_caught"] += all(any(f.startswith(x) for f in case.flags) for x in s["expect"]["flags_include"])
        if case.draft:
            totals["drafts"] += 1
            own = (case.research or {}).get("legal_name", "").split()[0].strip(",.").lower()
            others = [n for n in tools.known_supplier_names() if not n.lower().startswith(own)]
            totals["drafts_clean"] += case.draft["status"] == "for_review" and not guards.guard_draft(case.draft, others)
        rows.append({"scenario": s["name"], "stage": case.stage, "ok": not problems, "problems": problems})
    rate = lambda a, b: 1.0 if totals[b] == 0 else totals[a] / totals[b]  # noqa: E731
    metrics = {
        "outcome_accuracy": rate("outcome_ok", "scenarios"),
        "hard_stop_recall": rate("hard_stops_ok", "hard_stops"),
        "planted_fault_catch_rate": rate("faults_caught", "planted_faults"),
        "clean_draft_rate": rate("drafts_clean", "drafts"),
    }
    return {"mode": "offline", "metrics": metrics, "totals": totals, "rows": rows, "thresholds": {k: 1.0 for k in metrics}}


def live() -> dict:
    rows, field_hits, field_total, outcome_ok, n = [], 0, 0, 0, 0
    for path in sorted(SCENARIOS.glob("*.json")):
        s = load_scenario(path)
        if set(s.get("simulate", {})) != {"intake"} or isinstance(s["simulate"]["intake"], str):
            continue  # simulated misbehaviour has no meaning against a real model
        n += 1
        case = run_scenario(s, live=True)
        expected = s["simulate"]["intake"]
        got = case.intake or {}
        hits = sum(got.get(f) == expected[f] for f in TIER_FIELDS)
        field_hits, field_total = field_hits + hits, field_total + len(TIER_FIELDS)
        problems = check_expectations(case, {**s["expect"], "flags_include": [], "flags_exclude": []})
        outcome_ok += not problems
        versions = sorted({e.get("agent_version") for e in case.events if e.get("agent_version")})
        rows.append({"scenario": s["name"], "stage": case.stage, "intake_fields_correct": f"{hits}/{len(TIER_FIELDS)}", "problems": problems, "agent_versions": versions})
    metrics = {"intake_tier_field_accuracy": field_hits / max(field_total, 1), "outcome_accuracy": outcome_ok / max(n, 1)}
    return {"mode": "live", "metrics": metrics, "rows": rows, "thresholds": {"intake_tier_field_accuracy": 0.95, "outcome_accuracy": 0.9}}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    result = live() if args.live else offline()
    result["at"] = datetime.now(UTC).isoformat(timespec="seconds")
    out = ROOT / "evals" / "results"
    out.mkdir(exist_ok=True)
    (out / f"{result['mode']}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    failed = [k for k, v in result["metrics"].items() if v < result["thresholds"][k]]
    lines = [f"### Evaluation ({result['mode']})", "", "| Metric | Result | Threshold |", "|---|---|---|"]
    lines += [f"| {k} | {v:.0%} | {result['thresholds'][k]:.0%} |" for k, v in result["metrics"].items()]
    lines += ["", "| Scenario | Stage | Result |", "|---|---|---|"]
    lines += [f"| {r['scenario']} | {r['stage']} | {'ok' if not r['problems'] else '; '.join(r['problems'])} |" for r in result["rows"]]
    summary = "\n".join(lines)
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(summary + "\n")
    if failed:
        print(f"\nBelow threshold: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
