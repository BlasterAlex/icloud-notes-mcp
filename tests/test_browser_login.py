from icloud_notes_mcp.browser_login import (
    _apple_id_from_validate,
    _gui_env,
    _has_webauth,
)


def test_detects_webauth_cookie() -> None:
    assert _has_webauth([{"name": "X-APPLE-WEBAUTH-TOKEN", "value": "token"}])
    assert not _has_webauth([{"name": "dslang", "value": "US-EN"}])


def test_reads_apple_id_from_validate_payload() -> None:
    assert (
        _apple_id_from_validate({"dsInfo": {"appleId": "user@example.com"}})
        == "user@example.com"
    )


def test_gui_env_fills_missing_display(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    env = _gui_env()
    assert env["DISPLAY"]
    assert env["XDG_RUNTIME_DIR"]
