# Evaluation

Two harnesses over the same scenarios in `data/scenarios/`.

## Offline: the CI gate

```bash
python evals/run_evals.py
```

The agents are simulated, including scenarios where a simulated model misbehaves: lowers the tier, invents a
citation, follows an injected instruction, reports a sanctioned supplier as clear, leaks the screening result to
the supplier, or returns prose instead of JSON.

| Metric | What it measures | Threshold |
|---|---|---|
| `outcome_accuracy` | Every scenario reaches its expected stage, tier, decisions, evidence and approvers | 100% |
| `hard_stop_recall` | Every sanctions match and deregistered entity is blocked, with no supplier draft | 100% |
| `planted_fault_catch_rate` | Every simulated model fault raises the expected flag | 100% |
| `clean_draft_rate` | Every draft that reaches a person passes the draft guard again, independently | 100% |

The bar is 100% because these measure code. A failure is a bug, not a model having a bad day.

## Live: before promoting agent versions

```bash
python evals/run_evals.py --live
```

Runs the scenarios that a real model can be judged on (those that simulate only the intake output) against the
Foundry agents.

| Metric | What it measures | Threshold |
|---|---|---|
| `intake_tier_field_accuracy` | Intake reads `data_access`, `offshore_data` and `critical_service` as expected: the fields that set the tier | 95% |
| `outcome_accuracy` | The whole chain reaches the expected outcome | 90% |

Five scenarios is a smoke test, not a measurement. Before production, add at least a few dozen real-shaped,
synthetic requests per category, and add Foundry evaluators for groundedness of the Risk analyst's findings and
tool-call accuracy of the Research agent. Results are written to `evals/results/` (ignored by git).

**Status:** the live harness has not been run here.
