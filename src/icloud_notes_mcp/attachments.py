"""Download note attachments and extract readable content."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from icloud_notes_mcp.config import data_dir, ensure_data_dir

SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_ATTACHMENT_BYTES = 80 * 1024 * 1024
MAX_RENDER_PAGES = 20
PDF_TEXT_MIN_CYRILLIC = 20
PDF_TEXT_MIN_WORDS = 4
RENDER_SCALE = 1800
RENDER_TIMEOUT_SEC = 180
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё]{4,}")

MAGIC_TYPES: tuple[tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
    (b"RIFF", "image/webp", ".webp"),
)


class AttachmentReadError(Exception):
    """User-facing error while reading an attachment."""


def attachments_dir() -> Path:
    return data_dir() / "attachments"


def safe_id(value: str, *, field: str) -> str:
    cleaned = value.strip()
    if not cleaned or not SAFE_ID.fullmatch(cleaned):
        raise AttachmentReadError(f"Некорректный {field}.")
    return cleaned


def detect_type(path: Path) -> tuple[str, str]:
    head = path.read_bytes()[:16]
    for magic, mime, suffix in MAGIC_TYPES:
        if head.startswith(magic):
            if mime == "image/webp" and b"WEBP" not in path.read_bytes()[:16]:
                continue
            return mime, suffix
    return "application/octet-stream", ""


def cache_dir(note_id: str, attachment_id: str) -> Path:
    ensure_data_dir()
    path = attachments_dir() / safe_id(note_id, field="note_id") / safe_id(
        attachment_id, field="attachment_id"
    )
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def cached_file(directory: Path) -> Path | None:
    files = [
        item
        for item in directory.iterdir()
        if item.is_file() and item.name.startswith("file")
    ]
    if not files:
        return None
    newest = max(files, key=lambda item: item.stat().st_mtime)
    if newest.stat().st_size <= 0:
        return None
    return newest


def store_download(downloaded: str, directory: Path) -> Path:
    source = Path(downloaded)
    size = source.stat().st_size
    if size <= 0:
        source.unlink(missing_ok=True)
        raise AttachmentReadError("Скачанный файл пустой.")
    if size > MAX_ATTACHMENT_BYTES:
        source.unlink(missing_ok=True)
        raise AttachmentReadError(
            f"Вложение больше {MAX_ATTACHMENT_BYTES // (1024 * 1024)} МБ, MCP его не сохраняет."
        )
    mime, suffix = detect_type(source)
    target = directory / f"file{suffix}"
    if target.exists():
        target.unlink()
    os.replace(source, target)
    target.chmod(0o600)
    return target


def text_looks_readable(text: str) -> bool:
    if not text.strip():
        return False
    controls = sum(ord(char) < 32 and char not in "\n\r\t\f" for char in text)
    if controls:
        return False
    cyrillic = sum("\u0400" <= char <= "\u04FF" for char in text)
    words = WORD_RE.findall(text)
    return cyrillic >= PDF_TEXT_MIN_CYRILLIC or len(words) >= PDF_TEXT_MIN_WORDS


def extract_pdf_text(path: Path) -> str:
    binary = shutil.which("pdftotext")
    if not binary:
        return ""
    result = subprocess.run(  # noqa: S603
        [binary, "-layout", str(path), "-"],
        check=False,
        capture_output=True,
        timeout=60,
    )
    if result.returncode != 0:
        return ""
    return result.stdout.decode("utf-8", "replace")


def pdf_page_count(path: Path) -> int | None:
    binary = shutil.which("pdfinfo")
    if not binary:
        return None
    result = subprocess.run(  # noqa: S603
        [binary, str(path)],
        check=False,
        capture_output=True,
        timeout=30,
        text=True,
    )
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return None
    return None


def render_pdf_pages(path: Path, directory: Path) -> list[str]:
    binary = shutil.which("pdftoppm")
    if not binary:
        return []
    for old in directory.glob("page-*.png"):
        old.unlink()
    prefix = directory / "page"
    try:
        result = subprocess.run(  # noqa: S603
            [
                binary,
                "-png",
                "-scale-to",
                str(RENDER_SCALE),
                "-f",
                "1",
                "-l",
                str(MAX_RENDER_PAGES),
                str(path),
                str(prefix),
            ],
            check=False,
            capture_output=True,
            timeout=RENDER_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        result = None
    pages = sorted(directory.glob("page-*.png"))
    if result is not None and result.returncode != 0 and not pages:
        return []
    for page in pages:
        page.chmod(0o600)
    return [str(page) for page in pages]


def readable_payload(
    path: Path,
    directory: Path,
    *,
    max_chars: int,
) -> dict[str, Any]:
    mime, _suffix = detect_type(path)
    payload: dict[str, Any] = {
        "path": str(path),
        "mime": mime,
        "size": path.stat().st_size,
        "text": None,
        "truncated": False,
        "pages": [],
        "page_count": None,
    }
    if mime == "application/pdf":
        text = extract_pdf_text(path)
        payload["page_count"] = pdf_page_count(path)
        payload["pages"] = render_pdf_pages(path, directory)
        if text_looks_readable(text):
            if max_chars > 0 and len(text) > max_chars:
                payload["text"] = text[:max_chars]
                payload["truncated"] = True
            else:
                payload["text"] = text
        else:
            payload["text"] = None
    elif mime.startswith("image/"):
        payload["pages"] = [str(path)]
    return payload
