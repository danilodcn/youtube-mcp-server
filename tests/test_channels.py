"""Tests for local multi-channel account storage."""

import json

import pytest

from youtube_mcp.accounts import ChannelResolutionError, ChannelStore


def test_channel_store_saves_and_lists_channel_metadata(tmp_path):
    store = ChannelStore(tmp_path)

    channel = store.save_channel(
        "UC123",
        "Cooking",
        "@cook",
        '{"token": "access", "scopes": []}',
    )

    assert channel["channel_id"] == "UC123"
    assert channel["title"] == "Cooking"
    assert channel["handle"] == "@cook"
    assert (tmp_path / "channels" / "UC123" / "token.json").exists()
    assert json.loads(
        (tmp_path / "channels" / "UC123" / "meta.json").read_text()
    ) == {"channel_id": "UC123", "title": "Cooking", "handle": "@cook", "write_groups": []}
    assert store.list_channels()[0]["status"] == "valid"


def test_channel_lookup_accepts_id_handle_and_title(tmp_path):
    store = ChannelStore(tmp_path)
    store.save_channel("UC123", "Cooking", "@Cook", '{"token": "x"}')

    assert store.resolve("UC123")["channel_id"] == "UC123"
    assert store.resolve("@cook")["channel_id"] == "UC123"
    assert store.resolve("cook")["channel_id"] == "UC123"
    assert store.resolve("Cooking")["channel_id"] == "UC123"


def test_channel_resolution_requires_selection_when_multiple_exist(tmp_path):
    store = ChannelStore(tmp_path)
    store.save_channel("UC1", "Alpha", "@alpha", '{"token": "x"}')
    store.save_channel("UC2", "Beta", "@beta", '{"token": "y"}')

    with pytest.raises(ChannelResolutionError, match="Alpha.*Beta"):
        store.resolve()


def test_channel_resolution_uses_legacy_token_when_no_channels_exist(tmp_path):
    store = ChannelStore(tmp_path)
    (tmp_path / "token.json").write_text('{"token": "legacy"}')

    assert store.resolve()["legacy"] is True


def test_channel_store_removes_channel_by_any_alias(tmp_path):
    store = ChannelStore(tmp_path)
    store.save_channel("UC123", "Cooking", "@cook", '{"token": "x"}')

    removed = store.remove("COOK")

    assert removed["channel_id"] == "UC123"
    assert store.list_channels() == []


def test_auth_uses_context_channel_and_caches_credentials_per_channel(tmp_path):
    from unittest.mock import MagicMock

    from youtube_mcp.auth import YouTubeAuth, current_channel

    store = ChannelStore(tmp_path)
    first = store.save_channel("UC1", "Alpha", "@alpha", '{"token": "one"}')
    second = store.save_channel("UC2", "Beta", "@beta", '{"token": "two"}')
    auth = YouTubeAuth(config_dir=tmp_path)
    from youtube_mcp.auth import SCOPES

    creds_one = MagicMock(valid=True, scopes=SCOPES)
    creds_two = MagicMock(valid=True, scopes=SCOPES)
    auth._load_token = lambda: creds_one if current_channel.get() == "UC1" else creds_two

    token_one = current_channel.set(first["channel_id"])
    assert auth.credentials is creds_one
    current_channel.reset(token_one)
    token_two = current_channel.set(second["channel_id"])
    assert auth.credentials is creds_two
    current_channel.reset(token_two)
    token_one = current_channel.set(first["channel_id"])
    assert auth.credentials is creds_one
    current_channel.reset(token_one)


def test_expired_channel_token_requires_cli_login_without_browser(tmp_path):
    from unittest.mock import patch

    from youtube_mcp.auth import AuthError, YouTubeAuth, current_channel

    ChannelStore(tmp_path).save_channel(
        "UC1", "Alpha", "@alpha", '{"token":"expired","scopes":[]}'
    )
    auth = YouTubeAuth(config_dir=tmp_path)
    context_token = current_channel.set("UC1")
    try:
        with patch("youtube_mcp.auth.InstalledAppFlow.from_client_secrets_file") as flow:
            with pytest.raises(AuthError, match="youtube-studio-mcp login"):
                auth.authenticate()
            flow.assert_not_called()
    finally:
        current_channel.reset(context_token)


def test_login_channel_runs_local_oauth_and_persists_selected_channel(tmp_path):
    from unittest.mock import MagicMock, patch

    from youtube_mcp.auth import READONLY_SCOPES, YouTubeAuth

    secret = tmp_path / "client_secret.json"
    secret.write_text("{}")
    auth = YouTubeAuth(config_dir=tmp_path, client_secret_path=secret)
    credentials = MagicMock()
    credentials.to_json.return_value = '{"token":"access","scopes":[]}'
    flow = MagicMock()
    flow.run_local_server.return_value = credentials
    channel_response = {
        "items": [{"id": "UC9", "snippet": {"title": "Nine", "customUrl": "@nine"}}]
    }
    with patch(
        "youtube_mcp.auth.InstalledAppFlow.from_client_secrets_file",
        return_value=flow,
    ) as create_flow, patch(
        "youtube_mcp.auth.build"
    ) as build:
        build.return_value.channels.return_value.list.return_value.execute.return_value = (
            channel_response
        )
        result = auth.login_channel(write_groups=[])

    create_flow.assert_called_once_with(str(secret), READONLY_SCOPES)
    flow.run_local_server.assert_called_once_with(port=0, timeout_seconds=300)
    assert result["channel_id"] == "UC9"
    assert result["title"] == "Nine"
    assert result["handle"] == "@nine"
    assert (tmp_path / "channels" / "UC9" / "token.json").exists()


def test_authenticated_tools_expose_channel_parameter_in_mcp_schema():
    from inspect import signature

    from youtube_mcp.server import mcp

    excluded = {
        "youtube_list_channels",
        "youtube_compare_channels",
        "youtube_auth",
        "youtube_auth_status",
        "youtube_get_transcript",
    }
    for name, tool in mcp._tool_manager._tools.items():
        if name in excluded or name.startswith("youtube_search_suggestions"):
            continue
        assert "channel" in signature(tool.fn).parameters
        assert "channel" in tool.parameters["properties"]


def test_youtube_list_channels_returns_local_channel_metadata(tmp_path, monkeypatch):
    from youtube_mcp.server import youtube_list_channels

    store = ChannelStore(tmp_path)
    store.save_channel("UC1", "Alpha", "@alpha", '{"token":"ok"}')
    monkeypatch.setattr("youtube_mcp.server.auth.channel_store", store)

    assert youtube_list_channels() == {
        "channels": [
            {
                "channel_id": "UC1",
                "title": "Alpha",
                "handle": "@alpha",
                "write_groups": [],
                "status": "valid",
            }
        ]
    }


def test_auth_tool_directs_user_to_cli_and_status_lists_channels(tmp_path, monkeypatch):
    from youtube_mcp.server import youtube_auth, youtube_auth_status

    store = ChannelStore(tmp_path)
    store.save_channel("UC1", "Alpha", "@alpha", '{"token":"ok"}')
    monkeypatch.setattr("youtube_mcp.server.auth.channel_store", store)

    assert "youtube-studio-mcp login" in youtube_auth()["detail"]
    assert youtube_auth_status()["channels"][0]["channel_id"] == "UC1"


def test_channel_wrapper_scopes_call_and_adds_signed_in_as(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    from youtube_mcp.auth import current_channel
    from youtube_mcp.server import mcp
    from youtube_mcp.tools import channel as channel_tools

    store = ChannelStore(tmp_path)
    store.save_channel("UC1", "Alpha", "@alpha", '{"token":"ok"}')
    fake_auth = MagicMock()
    fake_auth.channel_store = store

    def build_service():
        assert current_channel.get() == "UC1"
        service = MagicMock()
        service.channels.return_value.list.return_value.execute.return_value = {
            "items": [{"id": "UC1", "snippet": {"title": "Alpha"}, "statistics": {}}]
        }
        return service

    fake_auth.build_youtube_service.side_effect = build_service
    monkeypatch.setattr(channel_tools, "auth", fake_auth)
    tool = mcp._tool_manager._tools["youtube_get_channel"]

    result = tool.fn(mine=True, channel="@alpha")

    assert result["signed_in_as"] == "Alpha"
    assert current_channel.get() is None


def test_main_login_accepts_write_groups_and_runs_channel_login(monkeypatch, capsys):
    from unittest.mock import MagicMock

    from youtube_mcp import server

    monkeypatch.setattr(server.auth, "login_channel", MagicMock(return_value={"title": "Alpha"}))

    server.main(["login", "--write-groups", "playlists,comments"])

    server.auth.login_channel.assert_called_once_with("playlists,comments")
    assert "Alpha" in capsys.readouterr().out


def test_main_channels_prints_configured_channels(tmp_path, monkeypatch, capsys):
    from youtube_mcp import server

    monkeypatch.setattr(server.auth, "channel_store", ChannelStore(tmp_path))
    server.auth.channel_store.save_channel("UC1", "Alpha", "@alpha", '{"token":"ok"}')

    server.main(["channels"])

    assert "Alpha" in capsys.readouterr().out


def test_main_logout_removes_selected_channel(tmp_path, monkeypatch, capsys):
    from youtube_mcp import server

    monkeypatch.setattr(server.auth, "channel_store", ChannelStore(tmp_path))
    server.auth.channel_store.save_channel("UC1", "Alpha", "@alpha", '{"token":"ok"}')

    server.main(["logout", "@alpha"])

    assert server.auth.channel_store.list_channels() == []
    assert "Alpha" in capsys.readouterr().out


def test_main_without_subcommand_runs_mcp(monkeypatch):
    from unittest.mock import MagicMock

    from youtube_mcp import server

    run = MagicMock()
    monkeypatch.setattr(server.mcp, "run", run)

    server.main([])

    run.assert_called_once_with()


def test_write_scope_validation_uses_active_channel_credentials(tmp_path):
    from unittest.mock import MagicMock

    from youtube_mcp.auth import SCOPES, AuthError, YouTubeAuth, current_channel

    store = ChannelStore(tmp_path)
    write_scopes = SCOPES + ["https://www.googleapis.com/auth/youtube"]
    store.save_channel(
        "UC1",
        "Alpha",
        "@alpha",
        json.dumps({"token": "one", "scopes": write_scopes}),
    )
    store.save_channel(
        "UC2",
        "Beta",
        "@beta",
        json.dumps({"token": "two", "scopes": SCOPES}),
    )
    auth = YouTubeAuth(config_dir=tmp_path)
    auth._credentials = MagicMock(scopes=write_scopes)
    context_token = current_channel.set("UC2")
    try:
        with pytest.raises(AuthError, match="missing scope"):
            auth.require_write_group("playlists")
    finally:
        current_channel.reset(context_token)
