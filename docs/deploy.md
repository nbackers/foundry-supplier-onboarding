# Deploy

Last reviewed: December 2026. **Not yet run end to end against a live subscription.** The Bicep builds cleanly and
the agent definitions build with the pinned SDK in CI; the steps below are the intended path. Please report what
you find with the *Verification result* issue template.

## Prerequisites

- An Azure subscription where you can create resource groups and role assignments (Owner, or Contributor plus
  Role Based Access Control Administrator).
- Model quota for the chosen model in the chosen region.
- Azure Developer CLI (`azd`), Azure CLI, Docker, Python 3.11 or later.
- Permission to create an app registration in Microsoft Entra ID, or someone who can.

## 1. Create the MCP API app registration

API Management validates tokens for this audience, and Container Apps authentication uses it.

```bash
az ad app create --display-name "contoso-supplier-data-mcp" --sign-in-audience AzureADMyOrg
APP_ID=$(az ad app list --display-name "contoso-supplier-data-mcp" --query "[0].appId" -o tsv)
az ad app update --id $APP_ID --identifier-uris "api://$APP_ID"
azd env set MCP_APP_CLIENT_ID $APP_ID
```

## 2. Provision and deploy

```bash
azd auth login
azd up
```

This creates the resource group, the Foundry resource and project with a model deployment, AI Search, Cosmos DB,
Container Apps with the MCP server, API Management and Application Insights, and the role assignments. azd writes
the outputs (endpoints, connection ids) into `.azure/<env>/.env`.

If `MCP_DIRECT_ACCESS_WARNING` is printed, step 1 was skipped.

## 3. Index the policies

```bash
pip install ".[search]"
azd env get-values > .env.local && set -a && . ./.env.local && set +a
python -m onboarding.knowledge --dry-run   # check the clauses
python -m onboarding.knowledge             # create the index and upload
```

Your own sign-in needs Search Index Data Contributor and Search Service Contributor, which the template grants to the
deploying principal.

## 4. Connect the project to the MCP endpoint

In the Foundry project, add a connection for the MCP server at `MCP_SERVER_URL`. Use the strongest authentication
your project offers for MCP tools at the time: an Entra identity requesting a token for `api://<MCP_APP_CLIENT_ID>`
is the target. Then:

```bash
azd env set MCP_CONNECTION_ID <connection id from the project>
```

Verify the current MCP authentication options in the Foundry documentation; they have changed through preview.

## 5. Create the agents

```bash
pip install ".[foundry]"
python -m onboarding provision --dry-run
python -m onboarding provision
```

Optional, preview: to add the Work IQ relationship agent, create a Work IQ connection in the project and set
`WORKIQ_CONNECTION_ID` before provisioning.

## 6. Evaluate, then pin

```bash
python evals/run_evals.py --live
```

If the metrics meet the thresholds, pin the versions `provision` printed:

```bash
azd env set AGENT_VERSIONS '{"intake":"1","research":"1","risk":"1","liaison":"1"}'
```

## 7. Run a case

```bash
python -m onboarding scenario data/scenarios/02-northwind-payroll-offshore.json --live
```

To run the worker in Azure, build the root `Dockerfile` into the registry and provision with
`deployOrchestrator=true` and `orchestratorImage` set.

## Remove everything

```bash
azd down --purge
```

`--purge` also purges the soft-deleted Foundry resource so the name can be reused.
