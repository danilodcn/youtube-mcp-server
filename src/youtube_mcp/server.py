"""YouTube MCP Server — FastMCP entry point."""

import argparse
import inspect
import json
import os
from functools import wraps

from mcp.server.fastmcp import FastMCP

from youtube_mcp.auth import (
    AuthError,
    YouTubeAuth,
    current_channel,
    in_mcp_call,
    parse_write_groups,
)
from youtube_mcp.utils.quota import QuotaTracker

mcp = FastMCP(
    "YouTube MCP Server",
    instructions="Comprehensive MCP server for YouTube Data API, Analytics API, and Reporting API",
)

# Shared state
auth = YouTubeAuth(
    client_secret_path=os.environ.get("YOUTUBE_MCP_CLIENT_SECRET"),
    config_dir=os.environ.get("YOUTUBE_MCP_CONFIG_DIR"),
    api_key=os.environ.get("YOUTUBE_API_KEY"),
)
quota = QuotaTracker()
_WRITE_TOOLS = {}


def write_tool(group: str):
    """Mark a function as an MCP tool enabled by a write group."""
    def register(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            tool_auth = function.__globals__.get("auth", auth)
            try:
                tool_auth.require_write_group(group)
            except AuthError as error:
                return {"error": str(error)}
            return function(*args, **kwargs)

        _WRITE_TOOLS[function.__name__] = (group, guarded)
        return guarded

    return register


def register_write_tools(server: FastMCP, write_groups):
    """Register write tools on a server for the selected groups."""
    groups = parse_write_groups(write_groups)
    enabled_groups = set(groups)
    if "all" in enabled_groups:
        enabled_groups = {group for group, _ in _WRITE_TOOLS.values()}
    for group, function in _WRITE_TOOLS.values():
        if group in enabled_groups:
            server.tool()(function)


# --- Auth tools ---


@mcp.tool()
def youtube_auth() -> dict:
    """Initiate OAuth 2.0 authentication flow.

    Opens a browser window for Google OAuth consent. Required before using
    any tools that access private channel data or analytics.
    """
    return {
        "status": "manual_login_required",
        "detail": "Run youtube-studio-mcp login in a terminal to authenticate a channel.",
    }


@mcp.tool()
def youtube_auth_status() -> dict:
    """Check current authentication status and quota usage."""
    return {
        "channels": auth.channel_store.list_channels(),
        "auth": auth.status() if not auth.channel_store.list_channels() else None,
        "quota": quota.status(),
    }


# --- Register tool modules ---
# Import tool modules so their @mcp.tool() decorators run

from youtube_mcp.tools import (  # noqa: E402
    analytics,  # noqa: F401
    channel,  # noqa: F401
    comments,  # noqa: F401
    compare,  # noqa: F401
    playlists,  # noqa: F401
    publishing,  # noqa: F401
    reporting,  # noqa: F401
    search,  # noqa: F401
    transcripts,  # noqa: F401
)

register_write_tools(mcp, os.environ.get("YOUTUBE_MCP_WRITE_GROUPS", ""))


@mcp.tool()
def youtube_list_channels() -> dict:
    """List locally configured channels without making API requests."""
    return {"channels": auth.channel_store.list_channels()}


def _wrap_authenticated_tools(server: FastMCP):
    """Add a channel selector and context scope to authenticated tools."""
    excluded = {
        "youtube_auth",
        "youtube_auth_status",
        "youtube_get_transcript",
        "youtube_list_channels",
        "youtube_compare_channels",
        "youtube_search_suggestions",
    }
    for name, tool in list(server._tool_manager._tools.items()):
        if name in excluded:
            continue
        original = tool.fn
        original_signature = inspect.signature(original)
        if "channel" in original_signature.parameters:
            continue
        parameters = list(original_signature.parameters.values())
        parameters.append(
            inspect.Parameter(
                "channel",
                inspect.Parameter.KEYWORD_ONLY,
                default=None,
                annotation=str | None,
            )
        )
        wrapped_signature = original_signature.replace(parameters=parameters)

        @wraps(original)
        def wrapped(*args, _original=original, **kwargs):
            selected_channel = kwargs.pop("channel", None)
            tool_auth = _original.__globals__.get("auth", auth)
            try:
                selected = tool_auth.channel_store.resolve(selected_channel)
            except Exception as error:
                return {"error": str(error)}
            selected_id = selected.get("channel_id")
            context_token = current_channel.set(selected_id)
            mcp_call_token = in_mcp_call.set(True)
            try:
                result = _original(*args, **kwargs)
            finally:
                in_mcp_call.reset(mcp_call_token)
                current_channel.reset(context_token)
            if isinstance(result, dict):
                result.setdefault("signed_in_as", selected.get("title"))
            return result

        wrapped.__signature__ = wrapped_signature
        wrapped.__annotations__ = {
            **getattr(original, "__annotations__", {}),
            "channel": str | None,
        }
        server._tool_manager.remove_tool(name)
        server.add_tool(
            wrapped,
            name=name,
            description=tool.description,
            annotations=tool.annotations,
            icons=tool.icons,
            meta=tool.meta,
        )


_wrap_authenticated_tools(mcp)


def main(argv: list[str] | None = None):
    """Run the MCP server or a local channel management command."""
    parser = argparse.ArgumentParser(prog="youtube-studio-mcp")
    commands = parser.add_subparsers(dest="command")
    login_parser = commands.add_parser("login", help="Authenticate a YouTube channel")
    login_parser.add_argument("--write-groups", default="")
    commands.add_parser("channels", help="List locally configured channels")
    logout_parser = commands.add_parser("logout", help="Remove a configured channel")
    logout_parser.add_argument("channel")
    args = parser.parse_args(argv)

    if args.command is None:
        mcp.run()
    elif args.command == "login":
        result = auth.login_channel(args.write_groups)
        print(json.dumps(result, indent=2))
    elif args.command == "channels":
        print(json.dumps(auth.channel_store.list_channels(), indent=2))
    elif args.command == "logout":
        result = auth.channel_store.remove(args.channel)
        print(f"Removed channel: {result.get('title', result['channel_id'])}")


if __name__ == "__main__":
    main()
