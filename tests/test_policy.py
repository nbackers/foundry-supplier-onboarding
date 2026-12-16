import unittest

from onboarding import policy


def req(**kw):
    base = {"supplier_name": "Fabrikam", "category": "marketing", "annual_spend_aud": 0, "data_access": "none", "offshore_data": False, "critical_service": False, "business_justification": "x", "missing_information": []}
    return {**base, **kw}


def research(register="active", sanctions="clear"):
    return {"register": {"found": register != "not_found", "registration_id": "CR-100231", "status": register, "jurisdiction": "Australia", "beneficial_ownership_disclosed": True},
            "sanctions": {"status": sanctions, "matches": []}, "history": {"previous_engagements": 0, "open_issues": [], "last_performance_rating": None}, "tool_calls": []}


def assessment(tier="low", **statuses):
    findings = [{"check": c, "status": s, "evidence": "e", "citation": {"policy_id": policy.CHECKS[c]["policy_id"], "clause": policy.CHECKS[c]["clause"]}} for c, s in statuses.items()]
    return {"findings": findings, "recommended_tier": tier, "rationale": "r"}


class TierTests(unittest.TestCase):
    def test_no_risk_factors_is_low(self):
        self.assertEqual(policy.inherent_tier(req())[0], "low")

    def test_boundaries(self):
        cases = [
            (req(data_access="internal"), "low"),                                       # 1
            (req(data_access="personal"), "medium"),                                    # 2
            (req(data_access="sensitive"), "medium"),                                   # 3
            (req(data_access="personal", offshore_data=True), "high"),                  # 4
            (req(data_access="sensitive", offshore_data=True), "high"),                 # 5
            (req(data_access="sensitive", offshore_data=True, critical_service=True), "critical"),  # 7
        ]
        for request, tier in cases:
            with self.subTest(request=request):
                self.assertEqual(policy.inherent_tier(request)[0], tier)

    def test_spend_bands(self):
        self.assertEqual(policy.inherent_tier(req(annual_spend_aud=250_000))[1], [])
        self.assertIn("annual spend above AUD 250,000 (+1)", policy.inherent_tier(req(annual_spend_aud=250_001))[1])
        self.assertIn("annual spend above AUD 1,000,000 (+2)", policy.inherent_tier(req(annual_spend_aud=1_000_001))[1])

    def test_required_checks_are_cumulative(self):
        self.assertEqual(policy.required_checks("low"), ["register", "sanctions"])
        self.assertEqual(set(policy.required_checks("medium")), {"register", "sanctions", "insurance", "ethical_sourcing"})
        self.assertEqual(len(policy.required_checks("critical")), len(policy.CHECKS))

    def test_every_check_cites_a_known_policy(self):
        for c in policy.CHECKS.values():
            self.assertIn(c["policy_id"], policy.POLICY_IDS)


class DecideTests(unittest.TestCase):
    def test_all_met_is_ready_for_approval(self):
        o = policy.decide(req(), research(), assessment(register="met", sanctions="met"))
        self.assertEqual((o.status, o.approvers), ("READY_FOR_APPROVAL", ["category_manager"]))

    def test_model_can_raise_tier(self):
        o = policy.decide(req(), research(), assessment("high"))
        self.assertEqual(o.tier, "high")
        self.assertIn("risk_owner", o.approvers)

    def test_model_cannot_lower_tier(self):
        o = policy.decide(req(data_access="sensitive", offshore_data=True, critical_service=True), research(), assessment("low"))
        self.assertEqual(o.tier, "critical")
        self.assertTrue(any(f.startswith("model_tier_lower_than_policy") for f in o.flags))

    def test_sanctions_match_blocks_whatever_the_assessment_says(self):
        o = policy.decide(req(), research(sanctions="match"), assessment(register="met", sanctions="met"))
        self.assertEqual((o.status, o.approvers), ("BLOCKED", ["compliance"]))

    def test_deregistered_blocks(self):
        self.assertEqual(policy.decide(req(), research(register="deregistered"), assessment()).status, "BLOCKED")

    def test_potential_match_needs_compliance(self):
        o = policy.decide(req(), research(sanctions="potential_match"), assessment())
        self.assertEqual(o.status, "DECISION_REQUIRED")
        self.assertEqual([(d["type"], d["owner"]) for d in o.decisions], [("sanctions_review", "compliance")])

    def test_register_not_found_needs_a_person(self):
        o = policy.decide(req(), research(register="not_found"), assessment())
        self.assertEqual([d["type"] for d in o.decisions], ["register_review"])

    def test_not_met_owner_depends_on_tier(self):
        medium = policy.decide(req(data_access="personal"), research(), assessment(insurance="not_met", ethical_sourcing="met"))
        high = policy.decide(req(data_access="personal", offshore_data=True), research(), assessment("high", insurance="not_met", ethical_sourcing="met", information_security="met", privacy="met", financial="met"))
        self.assertEqual(medium.decisions[0]["owner"], "procurement_lead")
        self.assertEqual(high.decisions[0]["owner"], "risk_owner")

    def test_missing_finding_is_evidence_needed(self):
        o = policy.decide(req(data_access="personal"), research(), assessment(insurance="met"))
        self.assertEqual((o.status, o.evidence_needed), ("AWAITING_EVIDENCE", ["ethical_sourcing"]))

    def test_decision_outranks_evidence(self):
        o = policy.decide(req(data_access="personal"), research(), assessment(insurance="not_met"))
        self.assertEqual(o.status, "DECISION_REQUIRED")
        self.assertEqual(o.evidence_needed, ["ethical_sourcing"])


if __name__ == "__main__":
    unittest.main()
