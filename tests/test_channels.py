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
