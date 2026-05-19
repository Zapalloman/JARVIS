"""Helpers for converting Tool definitions to LLM-specific wire formats."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis_core.tools.base import Tool


def tool_to_openai_schema(tool: Tool[Any, Any]) -> dict[str, Any]:
    """Return the OpenAI function-calling schema dict for a Tool.

    The JSON schema is also relaxed so numeric fields accept stringified
    numbers — Llama/Scout-class models tend to emit `"1"` instead of `1`,
    which Groq rejects server-side as `tool_use_failed` before our code
    runs. Pydantic in lax mode coerces back on the way in.
    """
    params = tool.args_schema.model_json_schema()
    _relax_numeric_types(params)
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": params,
        },
    }


def _relax_numeric_types(node: Any) -> None:
    """Recursively widen `type: integer|number` to also accept string."""
    if isinstance(node, dict):
        t = node.get("type")
        if t == "integer":
            node["type"] = ["integer", "string"]
        elif t == "number":
            node["type"] = ["number", "string"]
        for v in node.values():
            _relax_numeric_types(v)
    elif isinstance(node, list):
        for item in node:
            _relax_numeric_types(item)
