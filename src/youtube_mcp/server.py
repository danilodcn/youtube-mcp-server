"""YouTube MCP Server — FastMCP entry point."""

import os
from functools import wraps

from mcp.server.fastmcp import FastMCP

from youtube_mcp.auth import AuthError, YouTubeAuth, parse_write_groups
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
    try:
        auth.authenticate()
        return {"status": "authenticated", "detail": auth.status()}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@mcp.tool()
def youtube_auth_status() -> dict:
    """Check current authentication status and quota usage."""
    return {
        "auth": auth.status(),
        "quota": quota.status(),
    }


# --- Register tool modules ---
# Import tool modules so their @mcp.tool() decorators run

from youtube_mcp.tools import (  # noqa: E402
    analytics,  # noqa: F401
    channel,  # noqa: F401
    comments,  # noqa: F401
    playlists,  # noqa: F401
    publishing,  # noqa: F401
    reporting,  # noqa: F401
    search,  # noqa: F401
    transcripts,  # noqa: F401
)

register_write_tools(mcp, os.environ.get("YOUTUBE_MCP_WRITE_GROUPS", ""))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
