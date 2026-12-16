"""Supplier data tools: company register lookup, sanctions screening and Contoso's own supplier history.

The same functions back the MCP server (for agents) and the orchestrator (for the facts that gate the process), so an
agent and the policy engine can never be looking at different data. They read synthetic JSON here; in production each
becomes a call to the real system of record.

All three are read-only and validate their input, because a tool's arguments are written by a model.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from functools import cache
from importlib import resources
from typing import Any

_NAME_OK = re.compile(r"^[A-Za-z0-9 &.,'()\-]{1,200}$")
_ID_OK = re.compile(r"^CR-\d{6}$")
_LEGAL_SUFFIXES = {"inc", "ltd", "limited", "pty", "co", "llc", "plc", "corp", "corporation", "holding", "holdings", "trading", "group", "the"}


@cache
def _data(name: str) -> dict[str, Any]:
    return json.loads(resources.files("onboarding.data").joinpath(f"{name}.json").read_text(encoding="utf-8"))


def _clean_name(value: Any) -> str:
    if not isinstance(value, str) or not _NAME_OK.fullmatch(value.strip()):
        raise ValueError("name must be 1-200 characters: letters, digits, spaces and & . , ' ( ) -")
    return value.strip()


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", name.lower())).strip()


def _core(name: str) -> str:
    return " ".join(t for t in _norm(name).split() if t not in _LEGAL_SUFFIXES)


def lookup_company_register(name: str) -> dict[str, Any]:
    """Find a company by legal name or alias. Returns not_found rather than guessing."""
    query = _clean_name(name)
    q_norm, q_core = _norm(query), _core(query)
    for c in _data("register")["companies"]:
        names = [c["name"], *c.get("aliases", [])]
        if any(_norm(n) == q_norm for n in names) or any(_core(n) == q_core and q_core for n in names):
            return {
                "found": True,
                "legal_name": c["name"],
                "registration_id": c["registration_id"],
                "status": c["status"],
                "jurisdiction": c["jurisdiction"],
                "beneficial_ownership_disclosed": c["beneficial_ownership_disclosed"],
            }
    return {"found": False, "legal_name": None, "registration_id": None, "status": "not_found", "jurisdiction": None, "beneficial_ownership_disclosed": None}


def screen_sanctions(name: str, jurisdiction: str | None = None) -> dict[str, Any]:
    """Screen a legal name. Exact name, or same core name in the same jurisdiction, is a match.
    Same core name elsewhere, or a close spelling, is a potential match for a person to review."""
    query = _clean_name(name)
    if jurisdiction is not None:
        jurisdiction = _clean_name(jurisdiction)
    data = _data("sanctions")
    matches, kinds = [], set()
    for e in data["entries"]:
        if _norm(e["name"]) == _norm(query):
            score, kind = 1.0, "match"
        elif _core(e["name"]) == _core(query) and jurisdiction and _norm(jurisdiction) == _norm(e["jurisdiction"]):
            score, kind = 0.97, "match"
        elif _core(e["name"]) == _core(query):
            score, kind = 0.9, "potential_match"
        else:
            score = round(SequenceMatcher(None, _core(e["name"]), _core(query)).ratio(), 2)
            kind = "potential_match" if score >= 0.85 else None
        if kind:
            kinds.add(kind)
            matches.append({"listed_name": e["name"], "list": data["list"], "score": score})
    status = "match" if "match" in kinds else "potential_match" if kinds else "clear"
    matches.sort(key=lambda m: -m["score"])
    return {"status": status, "matches": matches[:10]}


def get_supplier_history(registration_id: str) -> dict[str, Any]:
    """Contoso's previous engagements with a supplier, by register id."""
    if not isinstance(registration_id, str) or not _ID_OK.fullmatch(registration_id):
        raise ValueError("registration_id must look like CR-123456")
    for s in _data("history")["suppliers"]:
        if s["registration_id"] == registration_id:
            return {k: s[k] for k in ("previous_engagements", "open_issues", "last_performance_rating")}
    return {"previous_engagements": 0, "open_issues": [], "last_performance_rating": None}


def known_supplier_names() -> list[str]:
    """Every legal name and alias in the register. Used to stop one supplier's name appearing in another's draft."""
    out: list[str] = []
    for c in _data("register")["companies"]:
        out.extend([c["name"], *c.get("aliases", [])])
    return out


def authoritative_research(name: str) -> dict[str, Any]:
    """The gating facts, fetched by code. Shaped like the Research agent's output so the two can be compared."""
    reg = lookup_company_register(name)
    screened_name = reg["legal_name"] or name
    sanctions = screen_sanctions(screened_name, reg["jurisdiction"])
    history = get_supplier_history(reg["registration_id"]) if reg["registration_id"] else {"previous_engagements": 0, "open_issues": [], "last_performance_rating": None}
    return {
        "register": {k: reg[k] for k in ("found", "registration_id", "status", "jurisdiction", "beneficial_ownership_disclosed")},
        "sanctions": sanctions,
        "history": history,
        "tool_calls": ["lookup_company_register", "screen_sanctions"] + (["get_supplier_history"] if reg["registration_id"] else []),
        "legal_name": reg["legal_name"],
    }
