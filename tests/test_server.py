import pytest
from mcp import Client

from icloud_notes_mcp.server import mcp


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with Client(mcp, raise_exceptions=True) as connected:
        yield connected


@pytest.mark.anyio
async def test_lists_read_only_tools(client: Client) -> None:
    tools = await client.list_tools()
    names = {tool.name for tool in tools.tools}
    assert names == {
        "icloud_notes_auth_status",
        "icloud_notes_list_folders",
        "icloud_notes_list",
        "icloud_notes_search",
        "icloud_notes_get",
        "icloud_notes_get_attachment",
    }


@pytest.mark.anyio
async def test_auth_status_without_login_opens_browser(
    client: Client, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("ICLOUD_APPLE_ID", raising=False)
    from icloud_notes_mcp.session import reset_session

    reset_session()
    calls: list[str] = []

    def fake_login(**_kwargs):
        calls.append("login")
        raise RuntimeError("войди ключом доступа")

    monkeypatch.setattr(
        "icloud_notes_mcp.browser_login.login_with_browser",
        fake_login,
    )
    result = await client.call_tool("icloud_notes_auth_status", {})
    assert calls == ["login"]
    assert result.structured_content["ok"] is False
    assert "ключом доступа" in result.structured_content["error"]


@pytest.mark.anyio
async def test_list_without_session_opens_browser(
    client: Client, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ICLOUD_NOTES_MCP_HOME", str(tmp_path))
    monkeypatch.delenv("ICLOUD_APPLE_ID", raising=False)
    from icloud_notes_mcp.session import reset_session

    reset_session()
    calls: list[str] = []

    def fake_login(**_kwargs):
        calls.append("login")
        raise RuntimeError("войди ключом доступа")

    monkeypatch.setattr(
        "icloud_notes_mcp.browser_login.login_with_browser",
        fake_login,
    )
    result = await client.call_tool("icloud_notes_list", {"limit": 1})
    assert calls == ["login"]
    assert result.structured_content["ok"] is False
