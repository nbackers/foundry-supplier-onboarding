# Security policy

This is sample code, published as a reference. It is not a product and carries no support commitment, but security
reports are taken seriously.

## Reporting

Please **do not** open a public issue for a vulnerability. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository, with:

- what the issue is and where (file and line, or Bicep resource);
- how to reproduce it, with synthetic data only;
- what an attacker could achieve.

## In scope

- The guards, policy engine and workflow in `src/onboarding/`.
- The MCP server in `mcp_server/`.
- The infrastructure in `infra/`, including role assignments and the API Management policy.
- The GitHub Actions workflow.

## Not in scope

- Vulnerabilities in Microsoft Foundry, Azure services or the SDKs themselves. Report those to the
  [Microsoft Security Response Center](https://msrc.microsoft.com/).
- Prompt-injection examples that a pattern does not detect but that cannot change an outcome. The design does not
  rely on detection; see [docs/security.md](docs/security.md). Examples are still welcome as ordinary issues.

## What this repository never contains

No keys, connection strings, tenant ids, subscription ids or real data. Every service uses Microsoft Entra ID with
local authentication disabled. CI runs a secret scan on every push.
