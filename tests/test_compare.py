from unittest.mock import MagicMock

from youtube_mcp.auth import current_channel


def _service_for_context(service, channels):
    assert current_channel.get() in {item[0] for item in channels}
    return service


def _api_mocks(monkeypatch, channels):
    from youtube_mcp.tools import compare

    resolved = {
        alias: {"channel_id": channel_id, "title": title, "handle": handle}
        for channel_id, title, handle in channels
        for alias in (channel_id, title, handle)
    }
    monkeypatch.setattr(
        compare.auth.channel_store,
        "resolve",
        lambda channel: resolved[channel],
    )
    youtube = MagicMock()
    analytics = MagicMock()
    monkeypatch.setattr(
        compare.auth,
        "build_youtube_service",
        lambda: _service_for_context(youtube, channels),
    )
    monkeypatch.setattr(
        compare.auth,
        "build_youtube_analytics_service",
        lambda: _service_for_context(analytics, channels),
    )
    return youtube, analytics


def test_compare_requires_two_channels_without_api_calls(monkeypatch):
    from youtube_mcp.tools import compare

    youtube = MagicMock()
    monkeypatch.setattr(compare.auth, "build_youtube_service", lambda: youtube)

    result = compare.youtube_compare_channels(["UC1"])

    assert "at least two" in result["error"].lower()
    youtube.channels.assert_not_called()


def test_compare_returns_data_and_analytics_for_each_selected_channel(monkeypatch):
    from youtube_mcp.tools import compare

    youtube, analytics = _api_mocks(
        monkeypatch,
        [("UC1", "Alpha", "@alpha"), ("UC2", "Beta", "@beta")],
    )
    youtube.channels.return_value.list.return_value.execute.side_effect = [
        {"items": [{"id": "UC1", "snippet": {"title": "Alpha"}, "statistics": {
            "subscriberCount": "10", "viewCount": "100", "videoCount": "2"
        }}]},
        {"items": [{"id": "UC2", "snippet": {"title": "Beta"}, "statistics": {
            "subscriberCount": "20", "viewCount": "200", "videoCount": "4"
        }}]},
    ]
    analytics.reports.return_value.query.return_value.execute.side_effect = [
        {"columnHeaders": [{"name": "views"}, {"name": "estimatedMinutesWatched"}],
         "rows": [[5, 8]]},
        {"columnHeaders": [{"name": "views"}, {"name": "estimatedMinutesWatched"}],
         "rows": [[9, 12]]},
    ]

    result = compare.youtube_compare_channels(
        ["@alpha", "Beta"], start_date="2024-01-01", end_date="2024-01-31"
    )

    assert result["channels"] == [
        {
            "channel_id": "UC1", "title": "Alpha", "handle": "@alpha",
            "subscribers": 10, "total_views": 100, "video_count": 2,
            "analytics": {"views": 5, "estimatedMinutesWatched": 8},
        },
        {
            "channel_id": "UC2", "title": "Beta", "handle": "@beta",
            "subscribers": 20, "total_views": 200, "video_count": 4,
            "analytics": {"views": 9, "estimatedMinutesWatched": 12},
        },
    ]
    assert result["start_date"] == "2024-01-01"
    calls = analytics.reports.return_value.query.call_args_list
    assert [call.kwargs["ids"] for call in calls] == [
        "channel==MINE", "channel==MINE"
    ]
    assert all(call.kwargs["startDate"] == "2024-01-01" for call in calls)
    assert "estimatedRevenue" not in calls[0].kwargs["metrics"]


def test_compare_requests_revenue_only_when_enabled(monkeypatch):
    from youtube_mcp.tools import compare

    _, analytics = _api_mocks(
        monkeypatch, [("UC1", "Alpha", "@alpha"), ("UC2", "Beta", "@beta")]
    )

    compare.youtube_compare_channels(["UC1", "UC2"], include_revenue=True)

    query = analytics.reports.return_value.query
    assert "estimatedRevenue" in query.call_args.kwargs["metrics"]


def test_compare_isolates_channel_errors(monkeypatch):
    from youtube_mcp.tools import compare

    youtube, analytics = _api_mocks(
        monkeypatch,
        [("UC1", "Alpha", "@alpha"), ("UC2", "Beta", "@beta")],
    )
    youtube.channels.return_value.list.return_value.execute.side_effect = [
        RuntimeError("expired token"),
        {"items": [{"id": "UC2", "snippet": {"title": "Beta"}, "statistics": {}}]},
    ]
    analytics.reports.return_value.query.return_value.execute.return_value = {"rows": []}

    result = compare.youtube_compare_channels(["UC1", "UC2"])

    assert "expired token" in result["channels"][0]["error"]
    assert result["channels"][1]["channel_id"] == "UC2"


def test_compare_tool_is_registered_in_readonly_server():
    from youtube_mcp.server import mcp

    assert "youtube_compare_channels" in mcp._tool_manager._tools
