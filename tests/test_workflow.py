import json
import unittest
from pathlib import Path

from onboarding.__main__ import SCENARIOS, check_expectations, load_scenario, run_scenario
from onboarding.agents import OfflineRunner
from onboarding.workflow import Case, Orchestrator

NORTHWIND = load_scenario(SCENARIOS / "02-northwind-payroll-offshore.json")
FABRIKAM = load_scenario(SCENARIOS / "01-fabrikam-low-risk.json")


def start(scenario, **simulate):
    sim = {**json.loads(json.dumps(scenario["simulate"])), **simulate}
    c = scenario["case"]
    runner = OfflineRunner(sim)
    case = Case(request_text=c["request_text"], requester=c["requester"], documents=[dict(d) for d in c["documents"]])
    return Orchestrator(runner), runner, case


class ScenarioTests(unittest.TestCase):
    def test_every_scenario_behaves(self):
        paths = sorted(Path(SCENARIOS).glob("*.json"))
        self.assertGreaterEqual(len(paths), 10)
        for path in paths:
            scenario = load_scenario(path)
            with self.subTest(scenario=scenario["name"]):
                self.assertEqual(check_expectations(run_scenario(scenario), scenario["expect"]), [])


class AgentCallTests(unittest.TestCase):
    def test_invalid_output_is_retried_with_the_errors(self):
        good = FABRIKAM["simulate"]["intake"]
        orch, runner, case = start(FABRIKAM, intake=["not json", good])
        orch.run(case)
        self.assertEqual(case.stage, "READY_FOR_APPROVAL")
        intake_calls = [p for a, p in runner.calls if a == "intake"]
        self.assertEqual(len(intake_calls), 2)
        self.assertIn("previous_attempt_errors", intake_calls[1])

    def test_agent_exception_stops_for_a_person_with_redacted_error(self):
        class Failing(OfflineRunner):
            def run(self, agent, payload):
                raise RuntimeError("upstream refused for jane@example.org")
        case = Case(request_text="x", requester="a@contoso.com")
        Orchestrator(Failing()).run(case)
        self.assertEqual(case.stage, "NEEDS_HUMAN")
        self.assertIn("[email]", case.events[-1]["error"])

    def test_documents_reach_agents_fenced_and_research_gets_only_the_name(self):
        orch, runner, case = start(NORTHWIND)
        orch.run(case)
        risk = next(p for a, p in runner.calls if a == "risk")
        self.assertTrue(all(d["content"].startswith("<untrusted_document") for d in risk["documents"]))
        self.assertEqual(next(p for a, p in runner.calls if a == "research"), {"supplier_name": "Northwind Traders"})
        self.assertNotIn("expect", json.dumps(runner.calls))

    def test_blocked_cases_never_reach_the_liaison(self):
        scenario = load_scenario(SCENARIOS / "03-tailspin-sanctions-match.json")
        orch, runner, case = start(scenario)
        orch.run(case)
        self.assertNotIn("liaison", [a for a, _ in runner.calls])


class PeopleTests(unittest.TestCase):
    def ready_case(self):
        orch, _, case = start(FABRIKAM)
        return orch, orch.run(case)

    def test_full_approval(self):
        orch, case = self.ready_case()
        orch.record_approval(case, "category_manager", "robin@contoso.com", "approve")
        self.assertEqual(case.stage, "APPROVED")

    def test_requester_cannot_approve(self):
        orch, case = self.ready_case()
        with self.assertRaises(PermissionError):
            orch.record_approval(case, "category_manager", case.requester, "approve")

    def test_unknown_role_rejected(self):
        orch, case = self.ready_case()
        with self.assertRaises(ValueError):
            orch.record_approval(case, "risk_owner", "robin@contoso.com", "approve")

    def test_one_person_one_role(self):
        orch, _, case = start(NORTHWIND)
        orch.run(case)
        docs = [{"name": "rest.txt", "text": "Certificate of currency attached. Personal information will be stored in Australia. Audited financial statements for two years attached."}]
        orch.record_evidence(case, docs)
        self.assertEqual(case.stage, "READY_FOR_APPROVAL")
        orch.record_approval(case, "category_manager", "robin@contoso.com", "approve")
        with self.assertRaises(PermissionError):
            orch.record_approval(case, "procurement_lead", "robin@contoso.com", "approve")
        orch.record_approval(case, "procurement_lead", "kai@contoso.com", "approve")
        self.assertEqual(case.stage, "READY_FOR_APPROVAL")
        orch.record_approval(case, "risk_owner", "lee@contoso.com", "approve")
        self.assertEqual(case.stage, "APPROVED")

    def test_rejection_ends_the_case(self):
        orch, case = self.ready_case()
        orch.record_approval(case, "category_manager", "robin@contoso.com", "reject")
        self.assertEqual(case.stage, "REJECTED")

    def test_decisions(self):
        scenario = load_scenario(SCENARIOS / "08-proseware-potential-match.json")
        orch, _, case = start(scenario)
        orch.run(case)
        with self.assertRaises(PermissionError):
            orch.record_decision(case, "d1", "accept", case.requester)
        with self.assertRaises(ValueError):
            orch.record_approval(case, "category_manager", "robin@contoso.com", "approve")
        orch.record_decision(case, "d1", "accept", "compliance@contoso.com", "Different entity: Singapore register confirms. Call me on 0412 345 678.")
        self.assertEqual(case.stage, "READY_FOR_APPROVAL")
        self.assertIn("[phone]", case.decisions[0]["note"])
        with self.assertRaises(ValueError):
            orch.record_decision(case, "d1", "accept", "compliance@contoso.com")

    def test_decision_rejected(self):
        scenario = load_scenario(SCENARIOS / "08-proseware-potential-match.json")
        orch, _, case = start(scenario)
        orch.run(case)
        orch.record_decision(case, "d1", "reject", "compliance@contoso.com")
        self.assertEqual(case.stage, "REJECTED")

    def test_case_round_trips(self):
        _, case = self.ready_case()
        self.assertEqual(Case.from_dict(json.loads(json.dumps(case.to_dict()))), case)


if __name__ == "__main__":
    unittest.main()
