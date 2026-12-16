import unittest

from onboarding import schema, tools


class RegisterTests(unittest.TestCase):
    def test_alias_and_legal_name(self):
        for q in ("Fabrikam", "Fabrikam, Inc.", "fabrikam inc"):
            with self.subTest(q=q):
                self.assertEqual(tools.lookup_company_register(q)["registration_id"], "CR-100231")

    def test_not_found_does_not_guess(self):
        r = tools.lookup_company_register("Fabrikan")
        self.assertEqual((r["found"], r["status"]), (False, "not_found"))

    def test_rejects_unsafe_arguments(self):
        for bad in ("<script>", "a" * 201, "", None, "x; DROP TABLE", 42):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tools.lookup_company_register(bad)


class SanctionsTests(unittest.TestCase):
    def test_exact_legal_name_is_a_match(self):
        self.assertEqual(tools.screen_sanctions("Tailspin Toys Trading Ltd")["status"], "match")

    def test_same_core_same_jurisdiction_is_a_match(self):
        self.assertEqual(tools.screen_sanctions("Tailspin Toys", "Fictitia")["status"], "match")

    def test_same_core_elsewhere_is_potential(self):
        r = tools.screen_sanctions("Proseware, Inc.", "Singapore")
        self.assertEqual(r["status"], "potential_match")
        self.assertEqual(r["matches"][0]["listed_name"], "Proseware Holding Ltd")

    def test_close_spelling_is_potential(self):
        self.assertEqual(tools.screen_sanctions("Blue Yondar Shipping")["status"], "potential_match")

    def test_unrelated_is_clear(self):
        self.assertEqual(tools.screen_sanctions("Fabrikam, Inc.", "Australia"), {"status": "clear", "matches": []})


class HistoryTests(unittest.TestCase):
    def test_known_supplier(self):
        self.assertEqual(tools.get_supplier_history("CR-100555")["last_performance_rating"], "poor")

    def test_unknown_supplier_has_no_history(self):
        self.assertEqual(tools.get_supplier_history("CR-999999")["previous_engagements"], 0)

    def test_id_is_validated(self):
        with self.assertRaises(ValueError):
            tools.get_supplier_history("../../etc/passwd")


class AuthoritativeResearchTests(unittest.TestCase):
    def test_matches_research_schema(self):
        for name in ("Northwind", "Tailspin Toys", "Relecloud", "Trey Research"):
            with self.subTest(name=name):
                r = tools.authoritative_research(name)
                r.pop("legal_name")
                schema.validate("research", r)

    def test_screens_the_registered_legal_name(self):
        self.assertEqual(tools.authoritative_research("Tailspin")["sanctions"]["status"], "match")


if __name__ == "__main__":
    unittest.main()
