"""MCP tools for reading iCloud Notes."""

from __future__ import annotations

import logging
from typing import Any

from mcp.server import MCPServer
from mcp_types import ToolAnnotations

from icloud_notes_mcp.session import (
    NotesMcpError,
    auth_status,
    get_attachment,
    get_note,
    list_folders,
    list_notes,
    search_notes,
)

LOGGER = logging.getLogger(__name__)

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)

mcp = MCPServer(
    "icloud-notes",
    instructions=(
        "Read-only доступ к заметкам iCloud через тот же CloudKit API, "
        "что использует icloud.com/notes. Если сессии нет, сервер сам "
        "откроет Chrome для входа ключом доступа и дождётся его. "
        "Запись, удаление и чтение заметок с паролем не поддерживаются. "
        "Вложения можно скачать и прочитать: PDF рендерится в страницы, "
        "читаемый текстовый слой отдаётся дополнительно."
    ),
)


def _run(action: str, fn, **kwargs) -> dict[str, Any]:
    try:
        return fn(**kwargs)
    except NotesMcpError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - MCP tools must not crash the host
        LOGGER.exception("Notes MCP tool failed: %s", action)
        return {"ok": False, "error": f"{action}: {exc}"}


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_auth_status() -> dict[str, Any]:
    """Проверить, есть ли живая сессия iCloud и доступны ли Notes."""
    return _run("auth_status", auth_status, interactive=True)


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_list_folders() -> dict[str, Any]:
    """Список папок iCloud Notes: id, имя и родительская папка."""
    return _run("list_folders", list_folders)


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_list(folder_id: str | None = None, limit: int = 20) -> dict[str, Any]:
    """Список заметок. Без folder_id возвращает недавние, иначе заметки папки."""
    return _run("list_notes", list_notes, folder_id=folder_id, limit=limit)


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_search(
    query: str,
    limit: int = 20,
    include_body: bool = False,
    scan_limit: int = 200,
) -> dict[str, Any]:
    """Поиск по заголовку, сниппету и папке. include_body=true дополнительно читает текст."""
    return _run(
        "search_notes",
        search_notes,
        query=query,
        limit=limit,
        include_body=include_body,
        scan_limit=scan_limit,
    )


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_get(note_id: str, max_chars: int = 50_000) -> dict[str, Any]:
    """Прочитать одну заметку по id: текст, папка, даты и список вложений."""
    return _run("get_note", get_note, note_id=note_id, max_chars=max_chars)


@mcp.tool(annotations=READ_ONLY)
def icloud_notes_get_attachment(
    note_id: str,
    attachment_id: str,
    max_chars: int = 50_000,
) -> dict[str, Any]:
    """Скачать вложение заметки и прочитать его: путь к файлу, текст PDF или страницы скана."""
    return _run(
        "get_attachment",
        get_attachment,
        note_id=note_id,
        attachment_id=attachment_id,
        max_chars=max_chars,
    )


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    mcp.run()
