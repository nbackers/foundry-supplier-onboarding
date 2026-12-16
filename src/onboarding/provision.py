"""Create or update the Foundry prompt agents from agents/ (instructions, tools, response schemas).

    python -m onboarding provision --dry-run    build every definition with the real SDK classes, print them, call nothing
    python -m onboarding provision              create a new version of each agent in the Foundry project

Each run creates new agent versions; nothing is overwritten. Pin the versions that pass evaluation (see
evals/README.md) through AGENT_VERSIONS so production keeps using them until the next approved release.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import schema
from .agents import agent_name

AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"


def load_config(folder: Path = AGENTS_DIR) -> dict[str, Any]:
    return json.loads((folder / "agents.json").read_text(encoding="utf-8"))


def build_specs(env: dict[str, str] | None = None, folder: Path = AGENTS_DIR, include_optional: bool | None = None) -> list[dict[str, Any]]:
    """Plain-dict agent specs: everything needed to create the agents, with no SDK import. Tested offline."""
    env = dict(os.environ if env is None else env)
    cfg = load_config(folder)
    common = (folder / "_common.md").read_text(encoding="utf-8").strip()
    model = env.get(cfg["model_env"], "")
    specs = []
    for key, a in cfg["agents"].items():
        tools = [dict(cfg["tools"][t], key=t) for t in a["tools"]]
        if a.get("optional"):
            wanted = include_optional if include_optional is not None else all(env.get(t.get("project_connection_env", "")) for t in tools)
            if not wanted:
                continue
        resolved = []
        for t in tools:
            r = {k: v for k, v in t.items() if not k.endswith("_env")}
            for k, v in t.items():
                if k.endswith("_env"):
                    r[k[: -len("_env")]] = env.get(v, f"<{v}>")
            resolved.append(r)
        specs.append({
            "key": key,
            "name": agent_name(key, env.get("AGENT_NAME_PREFIX")),
            "description": a["description"],
            "model": model or f"<{cfg['model_env']}>",
            "instructions": common + "\n\n" + (folder / a["instructions"]).read_text(encoding="utf-8").strip(),
            "temperature": a.get("temperature"),
            "schema": a["schema"],
            "tools": resolved,
            "preview": bool(a.get("preview")),
            "rai_policy": env.get(cfg["rai_policy_env"]) or None,
        })
    return specs


def to_definition(spec: dict[str, Any]):
    """Convert a spec into azure-ai-projects 2.x model objects."""
    from azure.ai.projects import models as m  # noqa: PLC0415 - optional dependency

    tools = []
    for t in spec["tools"]:
        if t["type"] == "mcp":
            tools.append(m.MCPTool(
                server_label=t["server_label"],
                server_url=t["server_url"],
                allowed_tools=t["allowed_tools"],
                require_approval=t["require_approval"],
                project_connection_id=t["project_connection"],
            ))
        elif t["type"] == "azure_ai_search":
            tools.append(m.AzureAISearchTool(azure_ai_search=m.AzureAISearchToolResource(indexes=[
                m.AISearchIndexResource(project_connection_id=t["project_connection"], index_name=t["index_name"], query_type=t["query_type"], top_k=t["top_k"]),
            ])))
        elif t["type"] == "work_iq_preview":
            tools.append(m.WorkIQPreviewTool(project_connection_id=t["project_connection"]))
        else:
            raise ValueError(f"unknown tool type {t['type']}")
    kwargs: dict[str, Any] = {"model": spec["model"], "instructions": spec["instructions"], "tools": tools or None}
    if spec["temperature"] is not None:
        kwargs["temperature"] = spec["temperature"]
    if spec["schema"]:
        kwargs["text"] = m.PromptAgentDefinitionTextOptions(format=m.TextResponseFormatJsonSchema(
            name=spec["schema"], schema=schema.to_strict(spec["schema"]), strict=True,
        ))
    if spec["rai_policy"]:
        kwargs["rai_config"] = m.RaiConfig(rai_policy_name=spec["rai_policy"])
    return m.PromptAgentDefinition(**kwargs)


def provision(dry_run: bool = False) -> list[dict[str, str]]:
    specs = build_specs()
    definitions = [(s, to_definition(s)) for s in specs]
    if dry_run:
        for s, d in definitions:
            print(json.dumps({"name": s["name"], "definition": d.as_dict()}, indent=2)[:4000])
        return [{"name": s["name"], "version": "dry-run"} for s, _ in definitions]

    from azure.ai.projects import AIProjectClient  # noqa: PLC0415
    from azure.identity import DefaultAzureCredential  # noqa: PLC0415

    allow_preview = any(s["preview"] for s in specs)
    created = []
    with DefaultAzureCredential() as cred, AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=cred, allow_preview=allow_preview) as project:
        for s, d in definitions:
            v = project.agents.create_version(agent_name=s["name"], definition=d, description=s["description"], metadata={"solution": "contoso-supplier-onboarding", "schema": s["schema"] or "none"})
            created.append({"name": s["name"], "version": str(v.version)})
            print(f"{s['name']}: version {v.version}")
    return created
