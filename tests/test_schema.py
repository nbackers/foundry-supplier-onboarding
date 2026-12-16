import unittest

from onboarding import schema, tools


def intake(**kw):
    base = {"supplier_name": "Fabrikam", "category": "marketing", "annual_spend_aud": 1, "data_access": "none", "offshore_data": False, "critical_service": False, "business_justification": "x", "missing_information": []}
    return {**base, **kw}


class SchemaTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(schema.validate("intake", intake()), intake())

    def test_problems_are_all_reported(self):
        bad = intake(category="snacks", annual_spend_aud=-1, extra=True)
        del bad["offshore_data"]
        with self.assertRaises(schema.SchemaError) as ctx:
            schema.validate("intake", bad)
        joined = " ".join(ctx.exception.errors)
        for fragment in ("offshore_data: required", "extra: not allowed", "snacks", "below 0"):
            self.assertIn(fragment, joined)

    def test_bool_is_not_a_number(self):
        with self.assertRaises(schema.SchemaError):
            schema.validate("intake", intake(annual_spend_aud=True))

    def test_nullable_union(self):
        r = tools.authoritative_research("Relecloud")
        r.pop("legal_name")
        self.assertIsNone(r["register"]["registration_id"])
        schema.validate("research", r)

    def test_max_length(self):
        with self.assertRaises(schema.SchemaError):
            schema.validate("intake", intake(supplier_name="x" * 201))

    def test_parse_fenced_json(self):
        import json
        self.assertEqual(schema.parse_and_validate("intake", "```json\n" + json.dumps(intake()) + "\n```")["supplier_name"], "Fabrikam")

    def test_prose_is_rejected(self):
        with self.assertRaises(schema.SchemaError):
            schema.parse_and_validate("intake", "Sure! Here is the result.")

    def test_strict_schemas_meet_structured_output_rules(self):
        """Strict structured output needs every object closed and every property required."""
        def walk(node, path):
            if isinstance(node, dict):
                if node.get("type") == "object" or (isinstance(node.get("type"), list) and "object" in node["type"]):
                    self.assertIs(node.get("additionalProperties"), False, path)
                    self.assertEqual(set(node.get("required", [])), set(node.get("properties", {})), path)
                for k, v in node.items():
                    if k == "properties":
                        for name, sub in v.items():
                            walk(sub, f"{path}.{name}")
                    else:
                        walk(v, path)
            elif isinstance(node, list):
                for v in node:
                    walk(v, path)
        for name in schema.SCHEMAS:
            strict = schema.to_strict(name)
            self.assertNotIn("maxLength", str(strict))
            walk(strict, name)

    def test_strict_keeps_property_names(self):
        self.assertIn("evidence", schema.to_strict("risk")["properties"]["findings"]["items"]["properties"])


if __name__ == "__main__":
    unittest.main()
