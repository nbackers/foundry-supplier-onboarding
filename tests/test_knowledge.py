import unittest

from onboarding import knowledge, policy


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.chunks = knowledge.chunk_policies()

    def test_every_check_cites_a_clause_that_exists(self):
        clauses = {(c["policy_id"], c["clause"]) for c in self.chunks}
        for name, check in policy.CHECKS.items():
            with self.subTest(check=name):
                self.assertIn((check["policy_id"], check["clause"]), clauses)

    def test_policy_ids_match_the_engine(self):
        self.assertEqual({c["policy_id"] for c in self.chunks}, set(policy.POLICY_IDS))

    def test_ids_are_unique_and_search_safe(self):
        ids = [c["id"] for c in self.chunks]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.replace("-", "").replace("_", "").isalnum() for i in ids))


if __name__ == "__main__":
    unittest.main()
