"""JSON schemas for agent output: one source of truth for Foundry structured output and for local validation.

The same file is sent to Foundry as the agent's response format and is enforced here on every response, because
structured output narrows what a model returns but is not a substitute for checking it. The validator covers the
subset of JSON Schema these files use, with no dependencies.
"""

from __future__ import annotations

import copy
import json
from functools import cache
from importlib import resources
from typing import Any

SCHEMAS = ("intake", "research", "risk", "liaison")

# Keywords enforced locally that some structured-output implementations reject in strict mode.
_LOCAL_ONLY = {"maxLength", "minLength", "maxItems", "minItems", "minimum", "maximum", "title", "description"}


class SchemaError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]) + (" ..." if len(errors) > 5 else ""))
        self.errors = errors


@cache
def load(name: str) -> dict[str, Any]:
    if name not in SCHEMAS:
        raise KeyError(f"unknown schema {name!r}")
    text = resources.files("onboarding.schemas").joinpath(f"{name}.json").read_text(encoding="utf-8")
    return json.loads(text)


def to_strict(name: str) -> dict[str, Any]:
    """The schema as sent to Foundry: local-only keywords removed, everything else unchanged."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k == "properties":
                    out[k] = {name: strip(sub) for name, sub in v.items()}
                elif k not in _LOCAL_ONLY:
                    out[k] = strip(v)
            return out
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return strip(copy.deepcopy(load(name)))


def _type_ok(value: Any, t: str) -> bool:
    if t == "null":
        return value is None
    if t == "boolean":
        return isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "string":
        return isinstance(value, str)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    raise ValueError(f"unsupported type {t}")


def _check(value: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(_type_ok(value, t) for t in types):
            errors.append(f"{path}: expected {'/'.join(types)}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str) and "maxLength" in schema and len(value) > schema["maxLength"]:
        errors.append(f"{path}: longer than {schema['maxLength']} characters")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above {schema['maximum']}")
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                _check(item, schema["items"], f"{path}[{i}]", errors)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: required")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}.{key}: not allowed")
        for key, sub in props.items():
            if key in value:
                _check(value[key], sub, f"{path}.{key}", errors)


def validate(name: str, value: Any) -> dict[str, Any]:
    """Return the value if it matches the named schema, otherwise raise SchemaError listing every problem."""
    errors: list[str] = []
    _check(value, load(name), "$", errors)
    if errors:
        raise SchemaError(errors)
    return value


def parse_and_validate(name: str, text: str) -> dict[str, Any]:
    """Parse model text as JSON and validate it. Tolerates a fenced ```json block, nothing else."""
    body = text.strip()
    if body.startswith("```"):
        body = body.strip("`")
        body = body[4:] if body.lower().startswith("json") else body
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        raise SchemaError([f"$: not valid JSON ({exc.msg})"]) from exc
    return validate(name, value)
