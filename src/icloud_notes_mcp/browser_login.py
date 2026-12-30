"""Sign in to iCloud in Chrome with a passkey and persist the web session."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

import requests
from pyicloud.cookie_jar import PyiCloudCookieJar

from icloud_notes_mcp.config import (
    browser_profile_dir,
    cookie_dir,
    ensure_data_dir,
    save_config,
)

CHROME_DEBUG_PORT = 9333
LOGIN_TIMEOUT_SEC = 300
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3.1 Safari/605.1.15"
)
WEBAUTH_COOKIE = "X-APPLE-WEBAUTH-TOKEN"


def login_with_browser(*, timeout_sec: int = LOGIN_TIMEOUT_SEC) -> str:
    """Open Chrome, wait for passkey login, and save the iCloud web session."""
    ensure_data_dir()
    chrome = _chrome_command()
    profile = browser_profile_dir()
    profile.mkdir(parents=True, exist_ok=True)

    _log("Откроется Chrome. Войди в iCloud ключом доступа.")
    _log("Когда откроются Notes, сессия сохранится сама. Окно можно закрыть.")

    process = subprocess.Popen(  # noqa: S603
        [
            *chrome,
            f"--user-data-dir={profile}",
            f"--remote-debugging-port={CHROME_DEBUG_PORT}",
            "--no-first-run",
            "--no-default-browser-check",
            "https://www.icloud.com/notes",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=_gui_env(),
        start_new_session=True,
    )
    try:
        _wait_for_debug_port(timeout_sec=20)
        cookies = _wait_for_web_session(timeout_sec=timeout_sec)
        account = _validate_browser_cookies(cookies)
        apple_id = _apple_id_from_validate(account)
        _persist_pyicloud_session(apple_id, cookies)
        save_config(apple_id=apple_id)
        _log(f"Готово. Веб-сессия для {apple_id} сохранена.")
        return apple_id
    finally:
        _stop_chrome(process, profile)


def _chrome_command() -> list[str]:
    wrapper = Path("/var/lib/flatpak/exports/bin/com.google.Chrome")
    if wrapper.exists():
        return [str(wrapper)]
    flatpak = shutil.which("flatpak")
    if flatpak:
        return [flatpak, "run", "com.google.Chrome"]
    for candidate in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(candidate)
        if path:
            return [path]
    raise RuntimeError("Не найден Chrome. Поставь Google Chrome и повтори вход.")


def _wait_for_debug_port(*, timeout_sec: int) -> None:
    deadline = time.time() + timeout_sec
    url = f"http://127.0.0.1:{CHROME_DEBUG_PORT}/json/version"
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1) as response:  # noqa: S310
                if response.status == 200:
                    return
        except (URLError, TimeoutError, OSError):
            time.sleep(0.3)
    raise RuntimeError(
        "Chrome не открыл отладочный порт. Закрой лишние окна Chrome и повтори вход."
    )


def _wait_for_web_session(*, timeout_sec: int) -> list[dict[str, Any]]:
    from playwright.sync_api import sync_playwright

    deadline = time.time() + timeout_sec
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(
            f"http://127.0.0.1:{CHROME_DEBUG_PORT}"
        )
        try:
            while time.time() < deadline:
                cookies = _collect_cookies(browser)
                if _has_webauth(cookies):
                    try:
                        _validate_browser_cookies(cookies)
                        return cookies
                    except Exception:
                        pass
                time.sleep(1.5)
        finally:
            browser.close()
    raise RuntimeError(
        "Не дождался входа в iCloud. Войди ключом доступа в открывшемся Chrome."
    )


def _collect_cookies(browser: Any) -> list[dict[str, Any]]:
    cookies: list[dict[str, Any]] = []
    for context in browser.contexts:
        cookies.extend(context.cookies())
    return cookies


def _has_webauth(cookies: list[dict[str, Any]]) -> bool:
    return any(cookie.get("name") == WEBAUTH_COOKIE and cookie.get("value") for cookie in cookies)


def _validate_browser_cookies(cookies: list[dict[str, Any]]) -> dict[str, Any]:
    session = requests.Session()
    session.headers.update(
        {
            "Origin": "https://www.icloud.com",
            "Referer": "https://www.icloud.com/",
            "User-Agent": USER_AGENT,
        }
    )
    for cookie in cookies:
        domain = str(cookie.get("domain") or "")
        if "icloud.com" not in domain and "apple.com" not in domain:
            continue
        session.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=domain,
            path=cookie.get("path") or "/",
        )
    response = session.post(
        "https://setup.icloud.com/setup/ws/1/validate",
        data="null",
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or "dsInfo" not in payload:
        raise RuntimeError("iCloud validate не вернул данные аккаунта")
    return payload


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _gui_env() -> dict[str, str]:
    env = os.environ.copy()
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env.setdefault("XDG_RUNTIME_DIR", runtime)
    if not env.get("WAYLAND_DISPLAY"):
        if (Path(runtime) / "wayland-0").exists():
            env["WAYLAND_DISPLAY"] = "wayland-0"
    if not env.get("DISPLAY"):
        if Path("/tmp/.X11-unix/X0").exists():
            env["DISPLAY"] = ":0"
        elif Path("/tmp/.X11-unix/X1").exists():
            env["DISPLAY"] = ":1"
    return env


def _stop_chrome(process: subprocess.Popen[bytes], profile: Path) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    subprocess.run(  # noqa: S603
        ["pkill", "-f", f"--user-data-dir={profile}"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _apple_id_from_validate(payload: dict[str, Any]) -> str:
    ds_info = payload.get("dsInfo") or {}
    for key in ("appleId", "primaryEmail", "appleIdAlias"):
        value = str(ds_info.get(key) or "").strip()
        if value:
            return value
    raise RuntimeError("Не удалось узнать Apple ID из веб-сессии")


def _persist_pyicloud_session(apple_id: str, cookies: list[dict[str, Any]]) -> None:
    stem = "".join(char for char in apple_id if char.isalnum() or char == "_")
    jar_path = cookie_dir() / f"{stem}.cookiejar"
    session_path = cookie_dir() / f"{stem}.session"
    jar = PyiCloudCookieJar(filename=str(jar_path))
    for cookie in cookies:
        domain = str(cookie.get("domain") or "")
        if "icloud.com" not in domain and "apple.com" not in domain:
            continue
        jar.set(
            cookie["name"],
            cookie["value"],
            domain=domain,
            path=cookie.get("path") or "/",
        )
    jar.save(ignore_discard=True, ignore_expires=True)
    session_path.write_text(
        json.dumps({"client_id": "browser-passkey", "session_token": "browser-web-session"}),
        encoding="utf-8",
    )
    jar_path.chmod(0o600)
    session_path.chmod(0o600)
