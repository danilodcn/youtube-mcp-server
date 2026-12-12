"""Tests for conditional registration of write tools."""

from mcp.server.fastmcp import FastMCP

from youtube_mcp.server import mcp, register_write_tools

PUBLISHING_TOOLS = {
    "youtube_upload_video",
    "youtube_update_video",
    "youtube_set_thumbnail",
    "youtube_delete_video",
}
PLAYLIST_TOOLS = {
    "youtube_create_playlist",
    "youtube_update_playlist",
    "youtube_delete_playlist",
    "youtube_add_to_playlist",
    "youtube_remove_from_playlist",
}
COMMENT_TOOLS = {
    "youtube_post_comment",
    "youtube_reply_to_comment",
    "youtube_delete_comment",
}
REPORTING_TOOLS = {"youtube_reporting_create_job"}
WRITE_TOOLS = PUBLISHING_TOOLS | PLAYLIST_TOOLS | COMMENT_TOOLS | REPORTING_TOOLS


def _registered_tools(groups):
    server = FastMCP("test server")
    register_write_tools(server, groups)
    return set(server._tool_manager._tools)


def test_write_tools_are_disabled_by_default_and_reads_stay_registered():
    configured_tools = set(mcp._tool_manager._tools)
    registered_tools = _registered_tools([])

    assert not configured_tools.intersection(WRITE_TOOLS)
    assert registered_tools == set()
    assert {"youtube_list_playlists", "youtube_list_comments"}.issubset(
        configured_tools
    )


def test_write_tool_registration_selects_only_requested_groups():
    assert _registered_tools(["playlists", "comments"]) == (
        PLAYLIST_TOOLS | COMMENT_TOOLS
    )


def test_write_tool_registration_supports_all_groups():
    assert _registered_tools(["all"]) == WRITE_TOOLS


def test_write_functions_remain_importable():
    from youtube_mcp.tools.comments import youtube_post_comment
    from youtube_mcp.tools.playlists import youtube_create_playlist
    from youtube_mcp.tools.publishing import youtube_upload_video
    from youtube_mcp.tools.reporting import youtube_reporting_create_job

    assert callable(youtube_upload_video)
    assert callable(youtube_create_playlist)
    assert callable(youtube_post_comment)
    assert callable(youtube_reporting_create_job)
