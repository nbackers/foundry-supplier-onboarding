# Contributing

This is sample code. Contributions are welcome, with one standing rule: **nothing here should let a model decide
something that policy reserves for code or a person.**

## Especially useful

- **Verification results** from a real Foundry project: provisioning, the live evaluation, MCP through API
  Management, AI Search citations. Use the *Verification result* issue template.
- **New failure scenarios.** A model output the guards fail to catch is the most valuable contribution there is.
  Add it as a scenario in `data/scenarios/` with the expected outcome.
- **Corrections** where a product behaviour has changed since this was written.

## Pull requests

1. One concern per pull request.
2. Run `python -m unittest discover -s tests` and `python evals/run_evals.py` (set `PYTHONPATH=src:.`). Both must pass.
3. A change to `policy.py` needs the matching change in `knowledge/`, and the reverse. The tests check the two agree.
4. Do not weaken a guard to make a scenario pass. Fix the scenario's expectation only if it was wrong, and say why.
5. Never commit real supplier, customer or personal data, endpoints, tenant or subscription ids, or secrets.
   Use the fictional names already in the repo.
6. Keep the core (`src/onboarding/` except the Foundry, Cosmos, Search and telemetry adapters) free of dependencies.

## Code of conduct

Be constructive and assume good faith.
