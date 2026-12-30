import pytest

from icloud_notes_mcp.session import NotesMcpError, _connect, auth_status, reset_session


def test_cli_status_does_not_open_browser(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("ICLOUD_APPLE_ID", raising=False)
    reset_session()
    calls: list[str] = []

    def fake_login(**_kwargs):
        calls.append("login")
        return "user@example.com"

    monkeypatch.setattr(
        "icloud_notes_mcp.browser_login.login_with_browser",
        fake_login,
    )
    status = auth_status()
    assert status["ok"] is False
    assert calls == []


def test_interactive_connect_opens_browser_when_session_missing(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("ICLOUD_APPLE_ID", raising=False)
    reset_session()
    calls: list[str] = []

    def fake_login(**_kwargs):
        calls.append("login")
        raise RuntimeError("login window requested")

    monkeypatch.setattr(
        "icloud_notes_mcp.browser_login.login_with_browser",
        fake_login,
    )
    with pytest.raises(NotesMcpError, match="login window requested"):
        _connect(interactive=True)
    assert calls == ["login"]


def test_interactive_connect_retries_after_browser_login(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("ICLOUD_APPLE_ID", raising=False)
    reset_session()
    calls: list[str] = []

    logged_in = {"ok": False}

    def fake_login(**_kwargs):
        calls.append("login")
        logged_in["ok"] = True
        return "user@example.com"

    class FakeApi:
        notes = object()

    def fake_activate(_api):
        return logged_in["ok"]

    monkeypatch.setattr(
        "icloud_notes_mcp.browser_login.login_with_browser",
        fake_login,
    )
    monkeypatch.setattr("icloud_notes_mcp.session.apple_id", lambda: "user@example.com")
    monkeypatch.setattr(
        "icloud_notes_mcp.session.PyiCloudService",
        lambda *args, **kwargs: FakeApi(),
    )
    monkeypatch.setattr("icloud_notes_mcp.session._activate_web_session", fake_activate)
    monkeypatch.setattr(
        "icloud_notes_mcp.session.get_password_from_keyring",
        lambda _user: None,
    )

    api = _connect(interactive=True)
    assert isinstance(api, FakeApi)
    assert calls == ["login"]
