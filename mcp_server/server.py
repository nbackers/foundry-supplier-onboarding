"""Contoso supplier data as an MCP server: three read-only tools for agents.

Run locally:   python -m mcp_server.server              (streamable HTTP on 127.0.0.1:8080, path /mcp)
In Azure:      Azure Container Apps, reached only through Azure API Management (see infra/).

Security model
* Every tool is read-only and annotated as such. There is no write tool to misuse.
* Arguments are validated by the same functions the orchestrator uses (onboarding.tools); a model writes them.
* Authentication is enforced in front of the server: API Management validates a Microsoft Entra token and calls this
  app with its own managed identity, and Container Apps authentication rejects anything without a valid token.
  The server itself holds no secrets.
* DNS rebinding protection is on; allowed hosts come from MCP_ALLOWED_HOSTS.
* Tool results contain register and screening data only. Nothing is logged beyond the tool name and outcome.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from onboarding import tools

log = logging.getLogger("contoso.mcp")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

server = MCPServer(
    name="contoso-supplier-data",
    title="Contoso supplier data",
    instructions="Read-only lookups for supplier onboarding: company register, sanctions screening and Contoso supplier history.",
    version="0.1.0",
)


def _safe(tool: str, fn, *args: Any) -> dict[str, Any]:
    try:
        result = fn(*args)
        log.info("tool=%s outcome=ok", tool)
        return result
    except ValueError as exc:
        log.info("tool=%s outcome=invalid_argument", tool)
        return {"error": "invalid_argument", "message": str(exc)}


@server.tool(title="Look up the company register", annotations=READ_ONLY)
def lookup_company_register(name: str) -> dict[str, Any]:
    """Find a company by legal name or trading name. Returns registration id, status, jurisdiction and whether
    beneficial ownership is disclosed, or status not_found. Never guesses a close match."""
    return _safe("lookup_company_register", tools.lookup_company_register, name)


@server.tool(title="Screen against sanctions", annotations=READ_ONLY)
def screen_sanctions(name: str, jurisdiction: str | None = None) -> dict[str, Any]:
    """Screen a legal name (and its jurisdiction, from the register) against the sanctions list.
    Returns clear, potential_match or match, with the listed names and similarity scores."""
    return _safe("screen_sanctions", tools.screen_sanctions, name, jurisdiction)


@server.tool(title="Get Contoso's history with a supplier", annotations=READ_ONLY)
def get_supplier_history(registration_id: str) -> dict[str, Any]:
    """Contoso's previous engagements, open issues and last performance rating for a register id (CR-123456)."""
    return _safe("get_supplier_history", tools.get_supplier_history, registration_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    hosts = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*").split(",") if h.strip()]
    server.run(
        "streamable-http",
        host=os.environ.get("MCP_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8080")),
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts),
    )


if __name__ == "__main__":
    main()
