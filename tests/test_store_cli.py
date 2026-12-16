import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from onboarding.__main__ import main
from onboarding.store import JsonFileStore
from onboarding.workflow import Case


class StoreTests(unittest.TestCase):
    def test_round_trip_and_pending(self):
        with tempfile.TemporaryDirectory() as d:
            store = JsonFileStore(d)
            waiting, done = Case(request_text="a", requester="x@contoso.com"), Case(request_text="b", requester="x@contoso.com", stage="APPROVED")
            store.save(waiting)
            store.save(done)
            self.assertEqual(store.load(waiting.id), waiting)
            self.assertEqual([c.id for c in store.pending()], [waiting.id])

    def test_case_ids_cannot_escape_the_folder(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            JsonFileStore(d).load("../secrets")


class CliTests(unittest.TestCase):
    def test_submit_then_worker_offline_stops_for_a_person(self):
        with tempfile.TemporaryDirectory() as d:
            request = Path(d) / "req.json"
            request.write_text(json.dumps({"requester": "x@contoso.com", "request_text": "Fabrikam photography"}), encoding="utf-8")
            cwd = Path.cwd()
            try:
                import os
                os.chdir(d)
                with redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(["submit", str(request)]), 0)
                    self.assertEqual(main(["worker", "--offline"]), 0)
                # offline mode cannot read free text, so the worker hands the case to a person
                self.assertIn("NEEDS_HUMAN", out.getvalue())
            finally:
                os.chdir(cwd)

    def test_scenarios_command(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["scenarios"]), 0)


if __name__ == "__main__":
    unittest.main()
