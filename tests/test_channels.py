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
