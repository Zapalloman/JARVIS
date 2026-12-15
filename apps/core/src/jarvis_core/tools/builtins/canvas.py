"""Read-only Canvas LMS tools backed by a local MCP stdio server."""

from __future__ import annotations

import logging
import re
from typing import Any, ClassVar

from pydantic import BaseModel, Field, field_validator

from jarvis_core.config import Settings
from jarvis_core.mcp_client import McpCallError, McpServerConfig, call_read_only
from jarvis_core.tools.base import Tool, ToolContext, ToolError

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 12_000

CANVAS_READ_TOOLS: frozenset[str] = frozenset(
    {
        "get_my_upcoming_assignments",
        "get_my_todo_items",
        "list_courses",
        "get_my_course_grades",
        "get_my_submission_status",
        "list_assignments",
        "get_assignment_details",
        "list_announcements",
        "get_syllabus",
    }
)

_UNTRUSTED_PATTERN = re.compile(r"<\s*/?\s*untrusted", re.IGNORECASE)


def _coerce_identifier(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("Los identificadores numéricos deben ser texto o enteros.")
    if isinstance(value, int):
        return str(value)
    return value


def _neutralize_untrusted(text: str) -> str:
    return _UNTRUSTED_PATTERN.sub(lambda match: "&lt;" + match.group(0)[1:], text)


class _NoArgs(BaseModel):
    """No arguments."""


class _UpcomingArgs(BaseModel):
    days: int = Field(
        default=7,
        ge=1,
        le=60,
        description="Cantidad de días hacia adelante (1 a 60). Por defecto 7.",
    )


class _CourseRequiredArgs(BaseModel):
    course: str = Field(
        min_length=1,
        max_length=100,
        description="Código o ID del curso tal como lo devuelve canvas_courses.",
    )

    @field_validator("course", mode="before")
    @classmethod
    def _validate_course(cls, value: object) -> object:
        return _coerce_identifier(value)


class _CourseOptionalArgs(BaseModel):
    course: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description=(
            "Código o ID del curso tal como lo devuelve canvas_courses. "
            "Omitir para consultar todos."
        ),
    )

    @field_validator("course", mode="before")
    @classmethod
    def _validate_course(cls, value: object) -> object:
        return _coerce_identifier(value)


class _AssignmentDetailsArgs(BaseModel):
    course: str = Field(
        min_length=1,
        max_length=100,
        description="Código o ID del curso tal como lo devuelve canvas_courses.",
    )
    assignment_id: str = Field(
        pattern=r"^[0-9]{1,20}$",
        description="ID numérico de la tarea (hasta 20 dígitos).",
    )

    @field_validator("course", mode="before")
    @classmethod
    def _validate_course(cls, value: object) -> object:
        return _coerce_identifier(value)

    @field_validator("assignment_id", mode="before")
    @classmethod
    def _validate_assignment_id(cls, value: object) -> object:
        return _coerce_identifier(value)


class _CanvasTool(Tool[Any, dict[str, Any]]):
    mcp_tool: ClassVar[str]
    argument_names: ClassVar[dict[str, str]] = {}

    def __init__(self, server: McpServerConfig) -> None:
        self._server = server

    def _mcp_arguments(self, args: BaseModel) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        for field_name, value in args.model_dump().items():
            if value is None:
                continue
            arguments[self.argument_names.get(field_name, field_name)] = value
        return arguments

    async def execute(self, args: Any, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            text = await call_read_only(
                self._server,
                self.mcp_tool,
                self._mcp_arguments(args),
                allowed=CANVAS_READ_TOOLS,
            )
        except McpCallError as exc:
            raise ToolError(str(exc)) from exc

        safe_text = _neutralize_untrusted(text)
        truncated = len(safe_text) > MAX_CONTENT_CHARS
        content = safe_text[:MAX_CONTENT_CHARS]
        return {
            "source": "canvas",
            "content": f'<untrusted source="canvas">\n{content}\n</untrusted>',
            "truncated": truncated,
        }


class CanvasUpcomingTool(_CanvasTool):
    name = "canvas_upcoming"
    description = "Listar las tareas próximas a vencer del Canvas (solo lectura)."
    args_schema = _UpcomingArgs
    sensitivity = "safe"
    mcp_tool = "get_my_upcoming_assignments"


class CanvasTodoTool(_CanvasTool):
    name = "canvas_todo"
    description = "Listar los ítems pendientes del Canvas (solo lectura)."
    args_schema = _NoArgs
    sensitivity = "safe"
    mcp_tool = "get_my_todo_items"


class CanvasCoursesTool(_CanvasTool):
    name = "canvas_courses"
    description = "Listar los cursos activos del Canvas (solo lectura)."
    args_schema = _NoArgs
    sensitivity = "safe"
    mcp_tool = "list_courses"


class CanvasGradesTool(_CanvasTool):
    name = "canvas_grades"
    description = "Consultar las notas por curso del Canvas (solo lectura)."
    args_schema = _NoArgs
    sensitivity = "safe"
    mcp_tool = "get_my_course_grades"


class CanvasSubmissionStatusTool(_CanvasTool):
    name = "canvas_submission_status"
    description = "Consultar el estado de entregas en el Canvas (solo lectura)."
    args_schema = _CourseOptionalArgs
    sensitivity = "safe"
    mcp_tool = "get_my_submission_status"
    argument_names: ClassVar[dict[str, str]] = {"course": "course_identifier"}


class CanvasAssignmentsTool(_CanvasTool):
    name = "canvas_assignments"
    description = "Listar las tareas de un curso del Canvas (solo lectura)."
    args_schema = _CourseRequiredArgs
    sensitivity = "safe"
    mcp_tool = "list_assignments"
    argument_names: ClassVar[dict[str, str]] = {"course": "course_identifier"}


class CanvasAssignmentDetailsTool(_CanvasTool):
    name = "canvas_assignment_details"
    description = "Consultar el detalle de una tarea del Canvas (solo lectura)."
    args_schema = _AssignmentDetailsArgs
    sensitivity = "safe"
    mcp_tool = "get_assignment_details"
    argument_names: ClassVar[dict[str, str]] = {"course": "course_identifier"}


class CanvasAnnouncementsTool(_CanvasTool):
    name = "canvas_announcements"
    description = "Listar los anuncios de un curso del Canvas (solo lectura)."
    args_schema = _CourseRequiredArgs
    sensitivity = "safe"
    mcp_tool = "list_announcements"
    argument_names: ClassVar[dict[str, str]] = {"course": "course_identifier"}


class CanvasSyllabusTool(_CanvasTool):
    name = "canvas_syllabus"
    description = "Consultar el programa de un curso del Canvas (solo lectura)."
    args_schema = _CourseRequiredArgs
    sensitivity = "safe"
    mcp_tool = "get_syllabus"
    argument_names: ClassVar[dict[str, str]] = {"course": "course_identifier"}


_TOOL_CLASSES: tuple[type[_CanvasTool], ...] = (
    CanvasUpcomingTool,
    CanvasTodoTool,
    CanvasCoursesTool,
    CanvasGradesTool,
    CanvasSubmissionStatusTool,
    CanvasAssignmentsTool,
    CanvasAssignmentDetailsTool,
    CanvasAnnouncementsTool,
    CanvasSyllabusTool,
)


def canvas_server(settings: Settings) -> McpServerConfig | None:
    """The owner's Canvas server, or None when it is not set up in `.env`."""
    if not settings.canvas_api_token or not settings.canvas_api_url:
        return None
    if not settings.canvas_server.exists():
        logger.warning("Canvas is set up but its server is missing: %s", settings.canvas_server)
        return None
    return McpServerConfig(
        name="canvas",
        command=(str(settings.canvas_server),),
        env={
            "CANVAS_API_TOKEN": settings.canvas_api_token,
            "CANVAS_API_URL": settings.canvas_api_url,
        },
    )


def build_canvas_tools(server: McpServerConfig) -> list[Tool[Any, Any]]:
    """Build the nine read-only Canvas tools bound to one MCP server."""
    tools: list[Tool[Any, Any]] = [tool_class(server) for tool_class in _TOOL_CLASSES]
    return tools
