"""Authenticated pyicloud session for Notes reads."""

from __future__ import annotations

import logging
import threading
from typing import Any

from pyicloud import PyiCloudService
from pyicloud.exceptions import PyiCloudException, PyiCloudFailedLoginException
from pyicloud.services.notes.exceptions import (
    NoteLockedError,
    NoteNotFound,
    NotesAuthError,
    NotesZoneNotFoundError,
)
from pyicloud.utils import get_password_from_keyring, store_password_in_keyring

from icloud_notes_mcp.attachments import (
    AttachmentReadError,
    cache_dir,
    cached_file,
    readable_payload,
    store_download,
)
from icloud_notes_mcp.config import apple_id, cookie_dir, ensure_data_dir, save_config
from icloud_notes_mcp.serialize import folder_dict, matches_query, note_dict, summary_dict

LOGGER = logging.getLogger(__name__)

LOGIN_HINT = (
    "Нет живой сессии iCloud. Войди ключом доступа в Chrome: "
    "MCP откроет окно сам, либо выполни "
    "`/home/deck/Projects/icloud-notes-mcp/.venv/bin/icloud-notes-mcp login`."
)

_api: PyiCloudService | None = None
_login_lock = threading.Lock()


class NotesMcpError(Exception):
    """User-facing error for MCP tools."""


def reset_session() -> None:
    global _api
    _api = None


def _connect(*, authenticate: bool = True, interactive: bool = False) -> PyiCloudService:
    global _api
    if _api is not None:
        return _api

    api = _try_web_session()
    if api is not None:
        _api = api
        return api

    if interactive:
        _interactive_browser_login()
        api = _try_web_session()
        if api is not None:
            _api = api
            return api
        raise NotesMcpError("Не удалось открыть сессию iCloud после входа. " + LOGIN_HINT)

    user = apple_id()
    if not user:
        raise NotesMcpError(LOGIN_HINT)

    if not authenticate:
        raise NotesMcpError(LOGIN_HINT)

    password = get_password_from_keyring(user)
    if password:
        ensure_data_dir()
        try:
            api = PyiCloudService(
                user,
                password,
                cookie_directory=str(cookie_dir()),
                with_family=False,
                refresh_interval=None,
            )
        except PyiCloudFailedLoginException as exc:
            raise NotesMcpError(f"Не удалось войти в iCloud: {exc}. {LOGIN_HINT}") from exc
        except PyiCloudException as exc:
            raise NotesMcpError(_auth_error(exc)) from exc
        if api.requires_2fa or api.requires_2sa or not api.is_trusted_session:
            raise NotesMcpError(
                "Сессия iCloud не подтверждена. " + LOGIN_HINT
            )
        _api = api
        return api

    raise NotesMcpError(LOGIN_HINT)


def _try_web_session() -> PyiCloudService | None:
    user = apple_id()
    if not user:
        return None

    ensure_data_dir()
    password = get_password_from_keyring(user)
    try:
        api = PyiCloudService(
            user,
            password,
            cookie_directory=str(cookie_dir()),
            with_family=False,
            refresh_interval=None,
            authenticate=False,
        )
    except PyiCloudFailedLoginException as exc:
        raise NotesMcpError(f"Не удалось войти в iCloud: {exc}. {LOGIN_HINT}") from exc
    except PyiCloudException as exc:
        raise NotesMcpError(f"Ошибка iCloud: {exc}") from exc

    if _activate_web_session(api):
        return api
    return None


def _interactive_browser_login() -> None:
    from icloud_notes_mcp.browser_login import login_with_browser

    with _login_lock:
        if _api is not None or _try_web_session() is not None:
            return
        reset_session()
        try:
            login_with_browser()
        except Exception as exc:  # noqa: BLE001 - login errors must stay user-facing
            raise NotesMcpError(str(exc)) from exc


def _activate_web_session(api: PyiCloudService) -> bool:
    if not api.session.cookies.get("X-APPLE-WEBAUTH-TOKEN"):
        return False
    try:
        api.data = api._validate_token()
        api._update_state()
    except PyiCloudException:
        return False
    return bool(api.data.get("dsInfo"))


def _auth_error(exc: Exception) -> str:
    text = str(exc)
    if "503" in text or "Service Temporarily Unavailable" in text:
        return (
            "Apple отклонил парольный вход (503). "
            "Для этого аккаунта нужен вход ключом доступа через браузер. "
            + LOGIN_HINT
        )
    return f"Ошибка iCloud: {text}. {LOGIN_HINT}"


def auth_status(*, interactive: bool = False) -> dict[str, Any]:
    user = apple_id()
    cookies = cookie_dir()
    cookie_files = sorted(p.name for p in cookies.glob("*")) if cookies.is_dir() else []
    status: dict[str, Any] = {
        "ok": True,
        "apple_id": user,
        "configured": bool(user),
        "cookie_files": cookie_files,
        "authenticated": False,
        "trusted_session": False,
        "requires_2fa": False,
        "notes_available": False,
    }
    if not user and not interactive:
        status["ok"] = False
        status["error"] = LOGIN_HINT
        return status

    try:
        api = _connect(interactive=interactive)
    except NotesMcpError as exc:
        status["ok"] = False
        status["error"] = str(exc)
        status["apple_id"] = apple_id()
        status["configured"] = bool(apple_id())
        return status

    status["apple_id"] = apple_id()
    status["configured"] = bool(apple_id())
    status["authenticated"] = True
    status["trusted_session"] = bool(api.is_trusted_session)
    status["requires_2fa"] = bool(api.requires_2fa)
    try:
        next(api.notes.folders(), None)
        status["notes_available"] = True
    except Exception as exc:  # noqa: BLE001 - status probe must stay informative
        status["ok"] = False
        status["error"] = _notes_error(exc)
    return status


def list_folders() -> dict[str, Any]:
    notes = _notes()
    folders = [folder_dict(folder) for folder in notes.folders()]
    folders.sort(key=lambda item: ((item["name"] or "").casefold(), item["id"]))
    return {"ok": True, "count": len(folders), "folders": folders}


def list_notes(*, folder_id: str | None = None, limit: int = 20) -> dict[str, Any]:
    limit = _clamp(limit, default=20, maximum=100)
    notes = _notes()
    if folder_id:
        source = notes.in_folder(folder_id, limit=limit)
    else:
        source = notes.recents(limit=limit)
    items = [summary_dict(note) for note in source if not note.is_deleted]
    return {"ok": True, "count": len(items), "notes": items}


def search_notes(
    query: str,
    *,
    limit: int = 20,
    include_body: bool = False,
    scan_limit: int = 200,
) -> dict[str, Any]:
    needle = query.strip()
    if not needle:
        raise NotesMcpError("Пустой поисковый запрос.")
    limit = _clamp(limit, default=20, maximum=50)
    scan_limit = _clamp(scan_limit, default=200, maximum=500)
    notes = _notes()

    matches: list[dict[str, Any]] = []
    scanned = 0
    for summary in notes.iter_all():
        if summary.is_deleted:
            continue
        scanned += 1
        body = None
        if matches_query(summary, needle):
            matches.append(summary_dict(summary))
        elif include_body and not summary.is_locked:
            try:
                full = notes.get(summary.id)
            except (NoteLockedError, NoteNotFound):
                full = None
            if full is not None and matches_query(summary, needle, body=full.text):
                item = summary_dict(summary)
                item["matched_in"] = "body"
                matches.append(item)
        if len(matches) >= limit or scanned >= scan_limit:
            break

    return {
        "ok": True,
        "query": needle,
        "count": len(matches),
        "scanned": scanned,
        "truncated_scan": scanned >= scan_limit,
        "notes": matches,
    }


def get_note(note_id: str, *, max_chars: int = 50_000) -> dict[str, Any]:
    note_id = note_id.strip()
    if not note_id:
        raise NotesMcpError("Нужен note_id.")
    max_chars = _clamp(max_chars, default=50_000, maximum=200_000)
    notes = _notes()
    try:
        note = notes.get(note_id, with_attachments=True)
    except NoteLockedError:
        return {
            "ok": False,
            "locked": True,
            "id": note_id,
            "error": "Заметка закрыта паролем. Её текст MCP не читает.",
        }
    except NoteNotFound as exc:
        raise NotesMcpError(f"Заметка не найдена: {note_id}") from exc
    if note.is_deleted:
        raise NotesMcpError("Заметка в Recently Deleted, MCP её не отдаёт.")
    return {"ok": True, "note": note_dict(note, max_chars=max_chars)}


def get_attachment(
    note_id: str,
    attachment_id: str,
    *,
    max_chars: int = 50_000,
) -> dict[str, Any]:
    note_id = note_id.strip()
    attachment_id = attachment_id.strip()
    if not note_id:
        raise NotesMcpError("Нужен note_id.")
    if not attachment_id:
        raise NotesMcpError("Нужен attachment_id.")
    max_chars = _clamp(max_chars, default=50_000, maximum=200_000)
    notes = _notes()
    try:
        note = notes.get(note_id, with_attachments=True)
    except NoteLockedError:
        return {
            "ok": False,
            "locked": True,
            "id": note_id,
            "error": "Заметка закрыта паролем. Её вложения MCP не читает.",
        }
    except NoteNotFound as exc:
        raise NotesMcpError(f"Заметка не найдена: {note_id}") from exc
    if note.is_deleted:
        raise NotesMcpError("Заметка в Recently Deleted, MCP её не отдаёт.")

    attachment = next(
        (item for item in (note.attachments or []) if item.id == attachment_id),
        None,
    )
    if attachment is None:
        raise NotesMcpError("Вложение не найдено в этой заметке.")
    if not (attachment.download_url or attachment.preview_url or attachment.thumbnail_url):
        raise NotesMcpError("У этого вложения нет файла для скачивания.")

    try:
        directory = cache_dir(note_id, attachment.id)
        path = cached_file(directory)
        if path is None:
            downloaded = notes.download_attachment_to(attachment, str(directory))
            path = store_download(downloaded, directory)
        payload = readable_payload(path, directory, max_chars=max_chars)
    except AttachmentReadError as exc:
        raise NotesMcpError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - download errors must stay user-facing
        raise NotesMcpError(f"Не удалось прочитать вложение: {exc}") from exc

    return {
        "ok": True,
        "note_id": note.id,
        "note_title": note.title,
        "attachment": {
            "id": attachment.id,
            "filename": attachment.filename,
            "uti": attachment.uti,
            **payload,
        },
    }


def login_interactive(*, password_login: bool = False) -> None:
    if not password_login:
        from icloud_notes_mcp.browser_login import login_with_browser

        reset_session()
        try:
            user = login_with_browser()
        except Exception as exc:  # noqa: BLE001 - CLI should exit cleanly
            raise SystemExit(str(exc)) from exc
        api = _connect(authenticate=False)
        next(api.notes.recents(limit=1), None)
        print(f"Notes доступны для {user}.")
        return

    import getpass

    ensure_data_dir()
    current = apple_id() or ""
    prompt = f"Apple ID [{current}]: " if current else "Apple ID: "
    entered = input(prompt).strip()
    user = entered or current
    if not user:
        raise SystemExit("Apple ID не указан.")

    password = getpass.getpass("Пароль Apple ID: ")
    if not password:
        password = get_password_from_keyring(user) or ""
    if not password:
        raise SystemExit("Пароль не указан.")

    reset_session()
    try:
        api = PyiCloudService(
            user,
            password,
            cookie_directory=str(cookie_dir()),
            with_family=False,
            refresh_interval=None,
        )
    except PyiCloudFailedLoginException as exc:
        raise SystemExit(f"Неверный Apple ID или пароль: {exc}") from exc
    except PyiCloudException as exc:
        raise SystemExit(_auth_error(exc)) from exc

    if api.requires_2fa:
        if api.security_key_names:
            raise SystemExit(
                "Нужен security key: "
                + ", ".join(api.security_key_names)
                + ". Этот CLI умеет только код с устройства или SMS."
            )
        print("Нужен код двухфакторной аутентификации.")
        api.request_2fa_code()
        code = input("Код: ").strip()
        if not api.validate_2fa_code(code):
            raise SystemExit("Код не принят.")
        if not api.is_trusted_session:
            api.trust_session()
    elif api.requires_2sa:
        devices = api.trusted_devices
        for index, device in enumerate(devices):
            label = device.get("deviceName") or f"SMS {device.get('phoneNumber')}"
            print(f"{index}: {label}")
        raw = input("Номер устройства [0]: ").strip() or "0"
        device = devices[int(raw)]
        if not api.send_verification_code(device):
            raise SystemExit("Не удалось отправить код.")
        code = input("Код: ").strip()
        if not api.validate_verification_code(device, code):
            raise SystemExit("Код не принят.")

    save_config(apple_id=user)
    try:
        store_password_in_keyring(user, password)
        print("Пароль сохранён в системном keyring.")
    except Exception as exc:  # noqa: BLE001 - keyring is optional on Steam Deck
        print(f"Keyring недоступен ({exc}). Сессия сохранена в cookies.")

    # Touch Notes so a failed PCS handshake shows up during login, not later.
    next(api.notes.recents(limit=1), None)
    print(f"Готово. Сессия для {user} сохранена.")


def logout() -> None:
    reset_session()
    cookies = cookie_dir()
    if cookies.is_dir():
        for path in cookies.glob("*"):
            if path.is_file():
                path.unlink()
    print("Локальная сессия iCloud Notes MCP очищена.")


def _notes():
    api = _connect(interactive=True)
    try:
        return api.notes
    except Exception as exc:  # noqa: BLE001
        raise NotesMcpError(_notes_error(exc)) from exc


def _notes_error(exc: Exception) -> str:
    if isinstance(exc, NotesZoneNotFoundError):
        return "На этом Apple ID нет CloudKit-зоны Notes."
    if isinstance(exc, NotesAuthError):
        return "iCloud отказал в доступе к Notes. " + LOGIN_HINT
    text = str(exc)
    if "ZONE_NOT_FOUND" in text:
        return "На этом Apple ID нет CloudKit-зоны Notes."
    return f"Не удалось открыть Notes: {text}"


def _clamp(value: int, *, default: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return default
    return min(number, maximum)
