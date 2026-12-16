# Architecture

Last reviewed: December 2026. Product names and preview status change; check the current documentation.

## Logical view

```mermaid
flowchart LR
    subgraph people["People"]
        req(["Requester"])
        appr(["Approvers<br/>and Compliance"])
    end

    subgraph orch["Orchestrator · Python"]
        wf["Workflow<br/><small>state machine</small>"]
        pol["Policy engine<br/><small>tier, hard stops, approvers</small>"]
        grd["Guards<br/><small>fencing, citations, drafts, redaction</small>"]
    end

    subgraph foundry["Microsoft Foundry Agent Service"]
        a1["Intake"]
        a2["Research"]
        a3["Risk analyst"]
        a4["Liaison"]
    end

    subgraph tools["Tools"]
        apim["Azure API Management<br/><small>Entra token, rate limit</small>"]
        mcp["MCP server<br/><small>Azure Container Apps</small>"]
        srch[("Azure AI Search<br/><small>policy clauses</small>")]
    end

    db[("Azure Cosmos DB<br/><small>cases and events</small>")]
    obs["Application Insights<br/><small>OpenTelemetry</small>"]

    req -->|request and documents| wf
    wf <--> db
    wf --> grd --> a1 & a2 & a3 & a4
    a2 -->|MCP| apim --> mcp
    a3 -->|azure_ai_search| srch
    wf -->|gating facts, called directly| mcp
    grd --> pol --> wf
    wf -->|decisions and approvals| appr
    wf -.-> obs
    foundry -.-> obs

    style pol fill:#742774,stroke:#4A184A,color:#fff
    style grd fill:#742774,stroke:#4A184A,color:#fff
    style a1 fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style a2 fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style a3 fill:#0F6CBD,stroke:#0A4E8A,color:#fff
    style a4 fill:#0F6CBD,stroke:#0A4E8A,color:#fff
```

Purple is deterministic code. Blue is a model. The rule of the design: **agents propose, code decides.**

| Component | Product | Responsibility | Never does |
|---|---|---|---|
| Workflow | Python, `src/onboarding/workflow.py` | Calls one agent per stage, validates, records events, stops at every human gate | Route by model output |
| Policy engine | Python, `src/onboarding/policy.py` | Tier, required checks, hard stops, reserved decisions, approvers | Call a model |
| Guards | Python, `src/onboarding/guards.py` | Fence untrusted input, check citations, override gating facts, check drafts, redact telemetry | Trust a model's account of a tool result |
| Intake | Foundry prompt agent | Free-text request to structured fields | Assess risk |
| Research | Foundry prompt agent + MCP tool | Register, sanctions, history | Report a screen it could not run as clear |
| Risk analyst | Foundry prompt agent + Azure AI Search tool | One cited finding per required check; may recommend a higher tier | Lower a tier, cite a policy it did not retrieve |
| Liaison | Foundry prompt agent | Draft an evidence request | Send anything; mention screening, tier or other suppliers |
| MCP server | Azure Container Apps | Three read-only tools over the systems of record | Write anything |
| API Management | Azure API Management | Validate Entra tokens, rate limit, cap body size, call the backend with its own identity | Forward the caller's token |
| Case store | Azure Cosmos DB (serverless) | One document per case: stage, outputs, flags, events, decisions | Hold keys: local auth is disabled |
| Policy index | Azure AI Search | One document per policy clause, with `policy_id` and `clause` for citation | Accept key auth |

## The process

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> INTAKE_DONE: Intake agent
    INTAKE_DONE --> RESEARCH_DONE: Research agent + facts fetched by code
    RESEARCH_DONE --> ASSESSED: Risk analyst + guards
    ASSESSED --> BLOCKED: sanctions match or deregistered
    ASSESSED --> DECISION_REQUIRED: potential match, not met, injected document
    ASSESSED --> AWAITING_EVIDENCE: checks unknown (Liaison drafts)
    ASSESSED --> READY_FOR_APPROVAL: all required checks met
    DECISION_REQUIRED --> AWAITING_EVIDENCE: person accepts
    DECISION_REQUIRED --> READY_FOR_APPROVAL: person accepts
    DECISION_REQUIRED --> REJECTED: person rejects
    AWAITING_EVIDENCE --> RESEARCH_DONE: supplier replies
    READY_FOR_APPROVAL --> APPROVED: every required approver
    READY_FOR_APPROVAL --> REJECTED: any approver rejects
    RECEIVED --> NEEDS_HUMAN: agent output invalid twice
```

## One request, end to end

```mermaid
sequenceDiagram
    autonumber
    actor R as Requester
    participant W as Workflow
    participant G as Guards
    participant F as Foundry agents
    participant T as MCP via APIM
    participant S as AI Search
    participant P as Policy engine
    actor A as Approver

    R->>W: Request email and supplier documents
    W->>G: Fence request and documents, scan for instructions
    W->>F: Intake (fenced request)
    F-->>W: Structured request (schema-validated)
    W->>T: Register and sanctions, called by code
    W->>F: Research (supplier name only)
    F->>T: lookup, screen, history
    F-->>W: Research result
    W->>G: Compare with the facts, facts win
    W->>F: Risk analyst (request, research, tier, required checks, fenced documents)
    F->>S: Retrieve policy clauses
    F-->>W: Findings with citations
    W->>G: Remove invented or wrong citations, set facts
    W->>P: Decide
    P-->>W: Status, tier, decisions, evidence needed, approvers
    opt evidence needed
        W->>F: Liaison drafts a request
        W->>G: Check the draft for leaks
    end
    W-->>A: Decision or approval, with the evidence and flags
    A->>W: Approve or reject (separation of duties enforced in code)
```

## Identity and trust boundaries

```mermaid
flowchart TB
    subgraph tenant["Microsoft Entra tenant"]
        orchId["id-orchestrator<br/><small>user-assigned MI</small>"]
        apimId["id-apim<br/><small>user-assigned MI</small>"]
        mcpId["id-mcp<br/><small>user-assigned MI</small>"]
        projId["Foundry project<br/><small>system-assigned MI</small>"]
        appReg["MCP API<br/><small>app registration</small>"]
    end
    orchId -->|Azure AI User| proj["Foundry project"]
    orchId -->|Cosmos DB Data Contributor, database scope| cosmos[("Cosmos DB")]
    projId -->|Search Index Data Reader| search[("AI Search")]
    proj -->|token for MCP API audience| apim["API Management"]
    apim -->|validate-azure-ad-token| appReg
    apimId -->|token for MCP API| mcp["MCP container app"]
    mcp -->|Container Apps auth allows only id-apim| appReg
    mcpId -->|AcrPull| acr[("Container Registry")]
```

| Hop | Identity | Permission | Secret involved |
|---|---|---|---|
| Orchestrator to Foundry | `id-orchestrator` | Azure AI User on the project | None |
| Orchestrator to Cosmos DB | `id-orchestrator` | Built-in Data Contributor, `onboarding` database only | None |
| Foundry to AI Search | Project managed identity | Search Index Data Reader | None |
| Foundry to API Management | Per the project connection (see [deploy.md](deploy.md)) | Token for the MCP API audience | Depends on the MCP authentication your project supports |
| API Management to MCP | `id-apim` | Only application allowed by Container Apps authentication | None |
| Telemetry | Workload identity | Application Insights with local auth disabled | None |

The one place a secret might appear is the Foundry project connection to the MCP endpoint, if your project's MCP
tool cannot yet present an Entra token. If so, Foundry stores it in the connection; it never enters this code.

## Where data lives

| Data | Where | Retention |
|---|---|---|
| Request, documents, agent outputs, flags, decisions | Cosmos DB, one document per case | Set by your records policy; continuous backup is seven days |
| Policy clauses | AI Search index | Rebuilt from `knowledge/` |
| Agent conversations | Foundry Agent Service | Per the service's data handling for your project |
| Telemetry | Application Insights / Log Analytics | 30 days in `monitoring.bicep`; metadata only, never payloads |

## What changes in production

| Here | In production |
|---|---|
| Register, sanctions and history are JSON in the package | Calls to the real register API, screening provider and ERP behind the same three functions |
| One region, public endpoints with Entra auth | Private endpoints, a virtual network, egress control (see [security.md](security.md)) |
| Decisions and approvals through Python methods | A Teams adaptive card or a Power Apps view; the companion [workiq-supplier-onboarding](https://github.com/nbackers/workiq-supplier-onboarding) repo shows the Microsoft 365 side |
| Scheduled worker job polling Cosmos DB | Event-driven: Cosmos DB change feed or Service Bus to wake the worker |
