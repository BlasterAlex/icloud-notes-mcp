"""JSON-friendly projections of pyicloud Notes models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pyicloud.services.notes.models.dto import Attachment, Note, NoteFolder, NoteSummary


def isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def summary_dict(note: NoteSummary) -> dict[str, Any]:
    return {
        "id": note.id,
        "title": note.title,
        "snippet": None if note.is_locked else note.snippet,
        "modified_at": isoformat(note.modified_at),
        "folder_id": note.folder_id,
        "folder_name": note.folder_name,
        "locked": note.is_locked,
    }


def folder_dict(folder: NoteFolder) -> dict[str, Any]:
    return {
        "id": folder.id,
        "name": folder.name,
        "parent_id": folder.parent_id,
        "has_subfolders": folder.has_subfolders,
        "count": folder.count,
    }


def attachment_dict(attachment: Attachment) -> dict[str, Any]:
    downloadable = bool(
        attachment.download_url or attachment.preview_url or attachment.thumbnail_url
    )
    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "uti": attachment.uti,
        "size": attachment.size,
        "downloadable": downloadable,
    }


def note_dict(note: Note, *, max_chars: int) -> dict[str, Any]:
    payload = summary_dict(note)
    text = note.text or ""
    truncated = False
    if max_chars > 0 and len(text) > max_chars:
        text = text[:max_chars]
        truncated = True
    payload.update(
        {
            "text": None if note.is_locked else text,
            "truncated": truncated,
            "attachments": [
                attachment_dict(item) for item in (note.attachments or [])
            ],
        }
    )
    return payload


def matches_query(note: NoteSummary, query: str, *, body: str | None = None) -> bool:
    needle = query.casefold().strip()
    if not needle:
        return False
    parts = [note.title or "", note.folder_name or ""]
    if not note.is_locked:
        parts.append(note.snippet or "")
        if body:
            parts.append(body)
    haystack = "\n".join(parts).casefold()
    return needle in haystack
