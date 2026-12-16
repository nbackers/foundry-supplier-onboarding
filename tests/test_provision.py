import importlib.util
import unittest

from onboarding import provision, schema


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


ENV = {"FOUNDRY_MODEL_DEPLOYMENT": "model-deployment", "MCP_SERVER_URL": "https://apim.example.net/supplier-data/mcp", "MCP_CONNECTION_ID": "mcp-conn", "SEARCH_CONNECTION_ID": "search-conn"}
HAS_SDK = _installed("azure.ai.projects")
HAS_MCP = _installed("mcp")


class SpecTests(unittest.TestCase):
    def test_core_agents_only_without_work_iq(self):
        self.assertEqual([s["key"] for s in provision.build_specs(ENV)], ["intake", "research", "risk", "liaison"])

    def test_work_iq_agent_when_connection_set(self):
        specs = provision.build_specs({**ENV, "WORKIQ_CONNECTION_ID": "wiq"})
        rel = next(s for s in specs if s["key"] == "relationship")
        self.assertTrue(rel["preview"])
        self.assertEqual(rel["tools"][0]["type"], "work_iq_preview")

    def test_research_tools_are_read_only_and_allow_listed(self):
        research = next(s for s in provision.build_specs(ENV) if s["key"] == "research")
        (mcp,) = research["tools"]
        self.assertEqual(mcp["allowed_tools"], ["lookup_company_register", "screen_sanctions", "get_supplier_history"])
        self.assertEqual(mcp["server_url"], ENV["MCP_SERVER_URL"])
        self.assertTrue(mcp["server_url"].startswith("https://"))

    def test_only_research_and_risk_have_tools(self):
        tooled = {s["key"] for s in provision.build_specs(ENV) if s["tools"]}
        self.assertEqual(tooled, {"research", "risk"})

    def test_every_agent_gets_the_common_rules_and_a_schema(self):
        for s in provision.build_specs(ENV):
            self.assertIn("<untrusted_document>", s["instructions"])
            self.assertIn(s["schema"], schema.SCHEMAS)

    def test_missing_settings_are_visible_placeholders(self):
        specs = provision.build_specs({})
        self.assertEqual(specs[0]["model"], "<FOUNDRY_MODEL_DEPLOYMENT>")


@unittest.skipUnless(HAS_SDK, "azure-ai-projects not installed (pip install .[foundry])")
class SdkContractTests(unittest.TestCase):
    """Builds every definition with the real SDK classes. Catches field renames without calling Azure."""

    def test_definitions_build(self):
        for spec in provision.build_specs({**ENV, "WORKIQ_CONNECTION_ID": "wiq", "FOUNDRY_RAI_POLICY": "contoso-strict"}):
            with self.subTest(agent=spec["key"]):
                d = provision.to_definition(spec).as_dict()
                self.assertEqual(d["kind"], "prompt")
                self.assertEqual(d["model"], "model-deployment")
                if spec["schema"]:
                    self.assertEqual(d["text"]["format"]["type"], "json_schema")
                    self.assertTrue(d["text"]["format"]["strict"])


@unittest.skipUnless(HAS_MCP, "mcp not installed (pip install .[mcp])")
class McpServerTests(unittest.TestCase):
    def test_tools_are_registered_read_only(self):
        import asyncio

        from mcp_server.server import server
        tools = asyncio.run(server.list_tools())
        self.assertEqual(sorted(t.name for t in tools), ["get_supplier_history", "lookup_company_register", "screen_sanctions"])
        for t in tools:
            hints = t.annotations.model_dump(by_alias=True)
            self.assertTrue(hints["readOnlyHint"])
            self.assertFalse(hints["destructiveHint"])

    def test_invalid_argument_is_a_result_not_a_crash(self):
        from mcp_server.server import lookup_company_register
        self.assertEqual(lookup_company_register("<script>")["error"], "invalid_argument")


if __name__ == "__main__":
    unittest.main()
