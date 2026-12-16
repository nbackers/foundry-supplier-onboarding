# Design decisions

Last reviewed: December 2026. Each decision says what was chosen, what was rejected and what would change it.

## 1. A deterministic workflow, not an LLM router

**Chosen:** a state machine in code calls one agent per stage. Which agent runs next is a property of the stage.

**Rejected:** a supervisor agent, or connected agents, that decide which agent to call.

**Why:** supplier onboarding is a regulated process with a known shape. Routing by model adds cost, latency and a
failure mode (the model skips a step) without adding judgement the process needs. A fixed path is auditable and
testable without a model.

**Would change if:** the process had open-ended branches that cannot be enumerated. Then Microsoft Agent Framework
workflows, or a Foundry workflow agent, are the step up: they keep explicit edges and add model-driven ones only
where needed.

## 2. Agents propose, code decides

**Chosen:** agents extract, look up, assess and draft. The policy engine sets the tier, the hard stops, the reserved
decisions and the approvers. Guards correct the agents' outputs before the engine sees them.

**Why:** the outcomes that matter must hold when the model is wrong. They are unit tested, so a policy change is
a code change with a test, not a prompt edit that might or might not take.

**Cost:** policy lives in two places, `policy.py` and `knowledge/`. A test fails if the clauses the engine cites
do not exist in the policy text.

## 3. Facts that gate the process are fetched by code

**Chosen:** the orchestrator calls the register and sanctions tools itself, and the Research agent's answer is
compared with them. On any difference, the tool result is used and the difference is flagged.

**Rejected:** trusting the agent's report of its tool calls.

**Why:** a model relaying a sanctions result is a single point of failure for the most important control in the
process. The agent still adds value (it explains history and context), but it cannot change a fact.

## 4. One MCP server for agents and code

**Chosen:** the register, sanctions and history functions sit in one module, exposed to agents over MCP and called
directly by the orchestrator.

**Why:** the agent and the policy engine can never look at different data. MCP means the same server can be used
by Copilot Studio or a Microsoft 365 Copilot agent without changes, through the same API Management front door.

## 5. API Management in front of the MCP server

**Chosen:** API Management validates an Entra token, rate limits, caps request size and calls the backend with its
own managed identity. Container Apps authentication allows only that identity.

**Rejected:** exposing the container app directly with a shared key.

**Why:** one place for authentication, throttling, logging and, later, other consumers. No secret to rotate.

## 6. Structured output plus local validation

**Chosen:** each agent has a strict JSON schema response format in Foundry, and the same schema is enforced in code.

**Why:** structured output narrows what the model returns; it does not replace checking it. The local validator
also enforces length limits that strict mode does not accept, which bounds what reaches the case store.

## 7. Versioned agents, pinned in production

**Chosen:** `provision` creates new agent versions and never overwrites. Production pins versions through
`AGENT_VERSIONS`; a model deployment does not auto-upgrade.

**Why:** a change to instructions, tools or model is a release. It should pass the evaluation before it is used.

## 8. Foundry Agent Service for this part, Microsoft 365 for the other

**Chosen:** pro-code agents in Foundry for the systematic due diligence; the companion
[workiq-supplier-onboarding](https://github.com/nbackers/workiq-supplier-onboarding) repo uses Microsoft 365 Copilot,
Work IQ and Copilot Studio for the knowledge that lives in people's mail, meetings and files.

**Why:** the due diligence needs private tools, schema-bound output, CI evaluation and Azure networking. The
relationship knowledge needs the user's own permissions over Microsoft 365 data, which Work IQ provides without
copying that data anywhere. The overarching choice is described in
[agentic-reference-architecture](https://github.com/nbackers/agentic-reference-architecture).

## 9. No Key Vault

**Chosen:** no Key Vault in the template.

**Why:** there are no secrets. An empty vault suggests there should be. If a connection ever needs a secret, add a
vault with RBAC, purge protection and private access, and reference it from the connection.
