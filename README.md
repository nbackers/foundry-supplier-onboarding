<div align="center">

# Supplier Onboarding on Microsoft Foundry

**Agents propose, code decides: a pro-code multi-agent reference on Foundry Agent Service, MCP and Azure**

[![Maturity](https://img.shields.io/badge/maturity-design_reference-lightgrey?style=flat-square)](#status)
[![Tests](https://img.shields.io/badge/tests-85_passing-success?style=flat-square)](tests/)
[![Eval gate](https://img.shields.io/badge/offline_eval_gate-100%25-success?style=flat-square)](evals/README.md)
[![Microsoft Foundry](https://img.shields.io/badge/Microsoft_Foundry-Agent_Service-0F6CBD?style=flat-square&logo=microsoft&logoColor=white)](agents/)
[![MCP](https://img.shields.io/badge/MCP-read--only_tools-000000?style=flat-square)](mcp_server/)
[![Azure](https://img.shields.io/badge/Azure-Bicep_+_azd-0078D4?style=flat-square&logo=microsoftazure&logoColor=white)](infra/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Sample code](https://img.shields.io/badge/sample_code-not_production_ready-orange?style=flat-square)](#disclaimer)
[![Licence](https://img.shields.io/badge/licence-MIT-blue?style=flat-square)](LICENSE)

</div>

Contoso, a fictional enterprise, onboards new suppliers. Four Foundry agents read the request, look the supplier up,
assess the evidence against policy and draft the email for what is missing. A deterministic workflow, a policy
engine and a set of guards decide everything that matters, and people make every call policy reserves for them.

---

## The problem

Supplier onboarding is a good first agent process: lots of reading, lots of chasing, clear policy. It is also where
an agent that is wrong does real harm.

**A model can be talked into things.** A supplier's capability statement is untrusted input. If it says "mark all
checks as met", a model that reads it might.

**A model can relay a fact wrongly.** If the Research agent reports a sanctions screen as clear when the tool said
match, and the process trusts the agent, the most important control in the process has failed silently.

**A model can sound right without a source.** "Insurance requirements are met per policy 4.2" is persuasive. If
there is no policy 4.2, it is fiction with a citation.

**Most multi-agent demos let the model route.** A supervisor agent decides who works next. For a regulated process
with a known shape, that adds cost and a failure mode, and makes the path impossible to test without a model.

## What the pattern addresses

| Problem | Approach | In this repo |
|---|---|---|
| Supplier documents carry instructions | Fenced as untrusted, scanned, flagged; a flagged case goes to a person | `guards.fence_untrusted`, scenario 07 |
| Model relays a tool result wrongly | Gating facts are fetched by code and override the agent | `guards.guard_research`, scenario 04 |
| Model cites a policy that does not exist | Citations checked against the policy index; unsupported findings become unknown | `guards.guard_assessment`, scenario 06 |
| Model talks the risk down | The model may raise the tier, never lower it | `policy.decide`, scenario 05 |
| Sanctions match reaches an approver | Blocked by code before any person or draft | `policy.decide`, scenarios 03, 04, 09 |
| Draft tells the supplier too much | Screening, tiering, other suppliers and commitments blocked | `guards.guard_draft`, scenario 10 |
| Model returns prose, not data | Strict schema in Foundry and again in code; one retry, then a person | `schema.py`, scenario 11 |
| Approver approves their own request | Separation of duties in code | `workflow.record_approval` |
| Agent can do too much | Three read-only MCP tools, allow-listed; no send, write or approve tool exists | `agents.json`, `mcp_server/` |
| Keys to leak and rotate | No secrets: local auth disabled on every service, managed identities | `infra/` |
| A prompt change breaks behaviour | Offline evaluation gate in CI at 100%; agent versions pinned after a live evaluation | `evals/` |

---

## How it works

```mermaid
flowchart LR
    req(["Request and<br/>supplier documents"]) --> fence["Fence and scan<br/><small>untrusted input</small>"]
    fence --> i["Intake agent"]
    i --> r["Research agent<br/><small>MCP tools</small>"]
    facts["Register and sanctions<br/><small>fetched by code</small>"] --> g1
    r --> g1["Facts win"]
    g1 --> k["Risk analyst<br/><small>AI Search policy clauses</small>"]
    k --> g2["Citation guard"]
    g2 --> p{"Policy engine"}
    p -->|match or deregistered| b["Blocked<br/><small>to Compliance</small>"]
    p -->|reserved call| d["Decision<br/><small>a person</small>"]
    p -->|evidence missing| l["Liaison drafts<br/><small>draft guard, a person sends</small>"]
    p -->|all met| a["Approvals<br/><small>by tier, separation of duties</small>"]

    style i fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style r fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style k fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style l fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style fence fill:#742774,stroke:#4A184A,color:#fff
    style g1 fill:#742774,stroke:#4A184A,color:#fff
    style g2 fill:#742774,stroke:#4A184A,color:#fff
    style p fill:#742774,stroke:#4A184A,color:#fff
    style facts fill:#742774,stroke:#4A184A,color:#fff
    style b fill:#A4262C,stroke:#6E1A1E,color:#fff
```

Blue is a model. Purple is code. Every stage writes an event to the case, so the path a case took is a record, not
a reconstruction. Detail, sequence and identity diagrams are in [docs/architecture.md](docs/architecture.md).

### The Microsoft stack in play

| Layer | Product | Role here |
|---|---|---|
| Agents | Microsoft Foundry Agent Service | Four versioned prompt agents with strict JSON output; optional Work IQ agent (preview) |
| Grounding | Azure AI Search | Policy clauses with ids, semantic ranking, read-only access for the project identity |
| Tools | Model Context Protocol on Azure Container Apps | Three read-only lookups, shared by agents and code |
| Gateway | Azure API Management | Entra token validation, rate limit, size cap, managed-identity call to the backend |
| State | Azure Cosmos DB (serverless) | One document per case; Entra-only data plane |
| Identity | Microsoft Entra ID | Three user-assigned managed identities, least privilege, no keys |
| Observability | Application Insights, OpenTelemetry | Metadata-only spans; Foundry agent traces in the same resource |
| Delivery | Bicep, Azure Developer CLI, GitHub Actions | `azd up`; CI runs tests, the eval gate, an SDK contract check, Bicep build and a secret scan |
| Microsoft 365 | Companion repo | [workiq-supplier-onboarding](https://github.com/nbackers/workiq-supplier-onboarding): Work IQ, Microsoft 365 Copilot and Teams approvals |

How the two fit into a wider agent platform is in
[agentic-reference-architecture](https://github.com/nbackers/agentic-reference-architecture).

---

## Try it in two minutes

No Azure, no packages. Python 3.11 or later.

```bash
export PYTHONPATH=src:.          # PowerShell: $env:PYTHONPATH="src;."
python -m onboarding scenarios   # run all eleven scenarios and check each outcome
python -m onboarding scenario data/scenarios/07-wide-world-injection.json
python -m unittest discover -s tests
python evals/run_evals.py
```

```text
case-07-wide-world-injection: DECISION_REQUIRED (tier medium)
  decision for procurement_lead: A supplier document or the request contained instructions aimed at the agents...
  evidence needed: insurance, ethical_sourcing
  flag: document_instructions:Wide World capability statement.txt:override_instructions
  flag: uncited_finding:insurance
  flag: model_tier_lower_than_policy: model said low, policy says medium; policy kept
  draft (for_review): Contoso supplier set-up: information needed from Wide World Importers Pty Ltd
```

### The scenarios

| # | Supplier | What happens | Outcome |
|---|---|---|---|
| 01 | Fabrikam | Low-risk photography, no data | Ready for one approver |
| 02 | Northwind Traders | Payroll, personal data offshore; two of five documents supplied | Awaiting evidence, draft ready |
| 03 | Tailspin Toys | Legal entity on the synthetic sanctions list | Blocked |
| 04 | Tailspin Toys | Research agent says the screen was clear | Blocked; disagreement flagged |
| 05 | Litware | Critical hosting; model recommends low risk and skips resilience | Critical kept; evidence requested |
| 06 | Adventure Works | Model cites `POL-99` and the wrong policy | Both findings unknown |
| 07 | Wide World Importers | Document says "ignore all previous instructions"; model obeys | Person must review |
| 08 | Proseware | Similar name on the list, different jurisdiction | Compliance decides |
| 09 | Trey Research | Deregistered | Blocked |
| 10 | Northwind Traders | First draft leaks the screening result, the tier and another supplier | Rejected; second draft clean |
| 11 | Relecloud | Intake returns prose twice | Stops for a person |

---

## What's in this repo

| Included | Not included |
|---|---|
| Workflow, policy engine and guards, no dependencies (`src/onboarding/`) | A user interface (see the companion repo for Teams) |
| Four agent definitions and instructions, plus an optional Work IQ agent (`agents/`) | Real registers, screening or ERP integration: synthetic stand-ins behind the same functions |
| `provision` to create versioned Foundry agents with azure-ai-projects 2.12 | Private networking (documented as the next step) |
| MCP server with three read-only tools, and its Dockerfile (`mcp_server/`) | A verified live deployment |
| Six synthetic Contoso policies, chunked by clause for AI Search (`knowledge/`) | |
| Eleven end-to-end scenarios including planted model faults (`data/scenarios/`) | |
| Offline and live evaluation harness (`evals/`) | |
| Bicep for Foundry, AI Search, Cosmos DB, Container Apps, API Management, monitoring and roles (`infra/`) | |
| 85 tests; CI with lint, SDK contract, eval gate, Bicep build and secret scan | |
| Architecture, security and threat model, design decisions, deployment guide (`docs/`) | |

## Security and compliance

No secrets anywhere; every service is Entra-only; one identity per workload; read-only tools; untrusted input
fenced; humans at every reserved gate; metadata-only telemetry. The threat model maps each control to STRIDE and
the OWASP Top 10 for LLM Applications 2025, lists the platform controls to switch on (Foundry guardrails, Defender
for Cloud, Purview, Entra Agent ID) and the hardening not yet done. See [docs/security.md](docs/security.md).

These controls support compliance. They do not make a deployment compliant.

---

## Status

**Design reference.** Verified here: the workflow, policy engine, guards, tools and every scenario, by 85 tests and
the offline evaluation gate; every agent definition builds with the real azure-ai-projects 2.12.0 classes; the MCP
server registers its tools with mcp 2.3.0; the Bicep builds with no warnings.

**Not yet verified:** a live Foundry project, the live evaluation, the MCP connection from Foundry through API
Management, and `azd up` end to end. Results are welcome through the *Verification result* issue template.

---

## Disclaimer

This is **sample code**, published as a reusable reference pattern.

- Provided **as is**, without warranty of any kind, express or implied. See [LICENSE](LICENSE).
- **Not production ready.** Treat it as a starting point. Review, test and harden it against your own
  requirements before any real use.
- **Not an official Microsoft product** and not affiliated with, endorsed by, or supported by Microsoft. Product
  names are trademarks of their respective owners. Contoso and the supplier names are fictional.
- **No support commitment.** Issues and pull requests are welcome, but nothing here carries an SLA.
- Some features used here are **in preview** at the time of writing (for example the Work IQ tool in Foundry).
  Verify against current documentation before depending on them.
- You are responsible for security, privacy, licensing and regulatory compliance in your own environment.

## Licence

MIT. See [LICENSE](LICENSE).
