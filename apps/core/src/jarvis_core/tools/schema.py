"""Helpers for converting Tool definitions to LLM-specific wire formats."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis_core.tools.base import Tool


def tool_to_openai_schema(tool: Tool[Any, Any]) -> dict[str, Any]:
    """Return the OpenAI function-calling schema dict for a Tool."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.args_schema.model_json_schema(),
        },
    }
