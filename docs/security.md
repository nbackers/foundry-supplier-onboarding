# Security and compliance

Last reviewed: December 2026.

These controls are designed to **support** compliance obligations. They do not make a deployment compliant, and
nothing here has been assessed or certified. Run your own threat model, privacy impact assessment and security
review before any real use.

## Principles

1. **No secrets.** Every Azure service has local (key) authentication disabled. Workloads use user-assigned managed
   identities; people use their own Entra sign-in. There is no Key Vault because there is nothing to put in it.
2. **Least privilege, per workload.** Three identities, each with only the roles in [roles.bicep](../infra/modules/roles.bicep).
3. **Agents propose, code decides.** Hard stops, tiering, approvers and separation of duties are code, with tests.
4. **Untrusted by default.** Supplier documents and requests are fenced and scanned before any model sees them.
5. **Read-only tools.** The only tools an agent has are three read-only lookups, allow-listed by name.
6. **Humans at the gates.** No agent can approve, reject, block or send. Those are people, or code.
7. **Metadata, not payloads, in telemetry.** Traces carry allow-listed fields only, redacted.

## Threat model

STRIDE threats and the OWASP Top 10 for LLM Applications (2025) that apply to this design.

| Threat | Where | Control | Implemented in |
|---|---|---|---|
| **Prompt injection, indirect** (LLM01) | Supplier documents, request email | Fencing in `<untrusted_document>`; spoofed tags neutralised; instruction patterns flagged; a flagged document forces a person's review; every agent's instructions say fenced text is data | `guards.fence_untrusted`, `workflow._decide`, `agents/_common.md`, scenario 07 |
| Prompt injection changes an outcome | Risk analyst marks checks met | Findings without a valid citation become unknown; gating facts come from the tools; the model cannot lower the tier | `guards.guard_assessment`, `policy.decide`, scenarios 05-07 |
| **Sensitive information disclosure** (LLM02) | Draft to supplier | Draft guard blocks screening results, tiering, internal notes, other suppliers' names, commitments | `guards.guard_draft`, scenario 10 |
| Sensitive data in logs and traces | Telemetry | Allow-listed event keys; redaction of emails, phone numbers, card and account numbers | `guards.safe_event`, `guards.redact`, `telemetry.py` |
| **Supply chain** (LLM03) | Python packages, actions, base images | SDKs pinned; Dependabot for pip, actions and Docker; secret scanning in CI | `pyproject.toml`, `.github/` |
| **Improper output handling** (LLM05) | Every agent response | Strict JSON schema in Foundry and validated again locally; one retry with the errors, then a person | `schema.py`, `workflow._call`, scenario 11 |
| **Excessive agency** (LLM06) | Tools | Three read-only MCP tools, allow-listed in the agent definition; no write, send or approve tool exists | `agents.json`, `mcp_server/server.py` |
| Tool arguments written by a model | MCP server | Strict validation of every argument (character set, length, id format) | `tools.py` |
| **System prompt leakage** (LLM07) | Agent instructions | Instructions hold no secrets, ids or data; they are published in this repo | `agents/` |
| **Vector and embedding weaknesses** (LLM08) | Policy index | Index built only from owned policy files; read-only identity for the agent; citations checked against known policy ids | `knowledge.py`, `roles.bicep` |
| **Misinformation** (LLM09) | Findings | Cited or it didn't happen; an unsupported "met" becomes unknown and goes back to the supplier | `guards.guard_assessment` |
| **Unbounded consumption** (LLM10) | Agents, MCP | Bounded steps per run; one retry; API Management rate limit and body cap; model capacity set in Bicep | `workflow.run`, `mcp-api.xml`, `foundry.bicep` |
| Spoofing a caller of the MCP server | API Management | `validate-azure-ad-token` for the MCP API audience | `mcp-api.xml` |
| Bypassing API Management | MCP container app | Container Apps authentication accepts only API Management's identity | `containerapps.bicep` |
| DNS rebinding against the MCP server | MCP server | Host allow-list in the MCP transport | `mcp_server/server.py` |
| Elevation through a shared identity | All | One identity per workload; deployer roles optional and separate | `identities.bicep`, `roles.bicep` |
| Repudiation of a decision | Decisions and approvals | Who, when and the verdict recorded on the case; the requester cannot decide or approve; one person, one role | `workflow.record_decision`, `record_approval` |
| Tampering with case records | Cosmos DB | Entra-only data plane, database-scoped role, continuous backup | `cosmos.bicep` |
| Silent model change | Model deployment | `NoAutoUpgrade`; agent versions pinned through `AGENT_VERSIONS`; evaluation before promotion | `foundry.bicep`, `agents.py`, [evaluation](../evals/README.md) |

Prompt injection cannot be fully prevented by pattern matching. The pattern list is a floor. The design does not
rely on it: even when an injection is not detected, a model that follows it cannot block, approve, lower a tier,
invent a citation that survives the guard, or send anything.

## Microsoft platform controls to switch on

These sit outside the code and should be configured in the environment.

| Control | Product | Why |
|---|---|---|
| Content filters and Prompt Shields | Foundry guardrails (set `FOUNDRY_RAI_POLICY` to apply a named policy to every agent) | A model-level layer against jailbreaks and document attacks, in addition to the code guards |
| Threat protection for AI services | Microsoft Defender for Cloud | Alerts on suspicious prompts, credential misuse and anomalous use of the Foundry resource |
| Agent inventory and identity | Microsoft Entra Agent ID and the Foundry agent registry (preview at the time of writing) | Know which agents exist, who owns them and what they can reach |
| Data security posture for AI | Microsoft Purview | Discover sensitive data in prompts and responses; apply retention and audit |
| Policy compliance | Azure Policy | Deny resources with local auth enabled or public access where your standard requires it |
| Conditional Access for workload identities | Microsoft Entra | Restrict where the workload identities can sign in from |

## Data protection and privacy

- **Minimisation.** The Research agent receives only the supplier's name. The Liaison agent receives only the
  supplier's name and the list of missing checks. No agent receives personal data about the requester.
- **Residency.** Choose a region that meets your residency requirement for Foundry, Cosmos DB, AI Search and Log
  Analytics. Global Standard model deployments may process prompts outside the region; use a Data Zone or regional
  deployment type where your obligations require it.
- **Retention.** Cases hold supplier documents. Set a time-to-live or archive process to match your records policy.
- **Subject access and deletion.** One document per case, keyed by case id, makes a case easy to export or delete.

## Next hardening steps (not implemented)

| Step | Why |
|---|---|
| Private endpoints for Foundry, AI Search, Cosmos DB and Container Registry; Container Apps in a virtual network; API Management with virtual network integration | Remove public data-plane endpoints |
| Bring-your-own virtual network and storage for Foundry Agent Service | Keep agent state inside your network boundary |
| Customer-managed keys | Where your standard requires control of encryption keys |
| Pin GitHub Actions to commit SHAs | Stronger supply chain protection than major-version tags |
| A red-team run against the live agents (for example with PyRIT or the Foundry AI red teaming capability) | Measure, rather than assume, injection resistance |
| An evaluation of Risk analyst groundedness with Foundry evaluators | The offline gate tests the guards, not the model |

## Responsible AI

- People are told that agents prepared the findings and the draft, and every flag is shown to the person deciding.
- The model's recommendation never replaces a policy outcome, and a person makes every reserved call.
- The system describes organisations and evidence, never individuals.
- Known limitation: the Intake agent's reading of free text is the one model output that sets the tier. The live
  evaluation measures it ([evals/README.md](../evals/README.md)); a person should confirm the intake fields for high
  and critical tiers.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
